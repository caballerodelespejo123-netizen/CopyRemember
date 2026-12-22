import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import St from 'gi://St';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const IMAGE_MIMES = [
    'image/png',
    'image/jpeg',
    'image/webp',
    'image/bmp',
];

const MAX_IMAGE_BYTES = 20 * 1024 * 1024; // 20 MB safety cap
const DEBOUNCE_MS = 60;

function getBridgeSocketPath() {
    const runtimeDir = GLib.get_user_runtime_dir();
    if (runtimeDir && GLib.file_test(runtimeDir, GLib.FileTest.IS_DIR))
        return GLib.build_filenamev([runtimeDir, 'copy_remember_bridge.sock']);

    return GLib.build_filenamev([
        GLib.get_tmp_dir(),
        `copy_remember_bridge_${GLib.get_user_name()}.sock`,
    ]);
}

export default class CopyRememberBridgeExtension extends Extension {
    enable() {
        this._clipboard = St.Clipboard.get_default();
        this._selection = global.display.get_selection();
        this._cancellable = new Gio.Cancellable();
        this._encoder = new TextEncoder();
        this._debounceId = 0;

        this._ownerChangedId = this._selection.connect(
            'owner-changed',
            (_selection, selectionType, _selectionSource) => {
                if (selectionType !== Meta.SelectionType.SELECTION_CLIPBOARD)
                    return;
                this._scheduleCapture();
            }
        );

        // Notify an already-running CopyRemember instance that the bridge is live
        const sockPath = getBridgeSocketPath();
        if (Gio.File.new_for_path(sockPath).query_exists(null))
            this._sendJson(sockPath, {type: 'hello', version: '1.0.0'});
    }

    disable() {
        if (this._debounceId) {
            GLib.Source.remove(this._debounceId);
            this._debounceId = 0;
        }
        if (this._selection && this._ownerChangedId) {
            this._selection.disconnect(this._ownerChangedId);
            this._ownerChangedId = 0;
        }
        if (this._cancellable) {
            this._cancellable.cancel();
            this._cancellable = null;
        }
        this._selection = null;
        this._clipboard = null;
        this._encoder = null;
    }

    _scheduleCapture() {
        if (this._debounceId)
            GLib.Source.remove(this._debounceId);

        this._debounceId = GLib.timeout_add(
            GLib.PRIORITY_DEFAULT,
            DEBOUNCE_MS,
            () => {
                this._debounceId = 0;
                this._captureAndForward();
                return GLib.SOURCE_REMOVE;
            }
        );
    }

    _captureAndForward() {
        if (!this._clipboard)
            return;

        const sockPath = getBridgeSocketPath();
        if (!Gio.File.new_for_path(sockPath).query_exists(null))
            return;

        const mimetypes = this._clipboard.get_mimetypes(St.ClipboardType.CLIPBOARD) || [];
        if (mimetypes.length === 0)
            return;

        const imageMime = IMAGE_MIMES.find(m => mimetypes.includes(m)) || null;
        const hasText = mimetypes.some(
            m => m.startsWith('text/plain') || m === 'UTF8_STRING' || m === 'STRING'
        );
        const hasUriList = mimetypes.includes('text/uri-list');

        if (imageMime && !hasText) {
            this._readAndSendImage(sockPath, imageMime);
            return;
        }

        if (hasText) {
            this._clipboard.get_text(St.ClipboardType.CLIPBOARD, (_clip, text) => {
                const safeText = typeof text === 'string' ? text : '';
                const trimmed = safeText.trim();

                if (imageMime && !trimmed) {
                    this._readAndSendImage(sockPath, imageMime);
                    return;
                }

                // Browser "Copy Image" often includes both image data and its image URL
                if (
                    imageMime &&
                    hasUriList &&
                    trimmed &&
                    !trimmed.includes('\n') &&
                    /^(https?|file):\/\//i.test(trimmed)
                ) {
                    this._readAndSendImage(sockPath, imageMime);
                    return;
                }

                if (safeText.length > 0)
                    this._sendJson(sockPath, {type: 'text', text: safeText});
            });
            return;
        }

        if (imageMime)
            this._readAndSendImage(sockPath, imageMime);
    }

    _readAndSendImage(sockPath, mime) {
        if (!this._clipboard)
            return;

        this._clipboard.get_content(St.ClipboardType.CLIPBOARD, mime, (_clip, bytes) => {
            if (!bytes)
                return;

            const size = bytes.get_size();
            if (size <= 0 || size > MAX_IMAGE_BYTES)
                return;

            const raw = bytes.get_data();
            if (!raw || raw.length === 0)
                return;

            const dataB64 = GLib.base64_encode(raw);
            if (!dataB64)
                return;

            this._sendJson(sockPath, {
                type: 'image',
                mime,
                data_b64: dataB64,
            });
        });
    }

    _sendJson(sockPath, payload) {
        if (!this._encoder)
            return;

        let payloadBytes;
        try {
            payloadBytes = this._encoder.encode(`${JSON.stringify(payload)}\n`);
        } catch (_e) {
            return;
        }

        const address = Gio.UnixSocketAddress.new(sockPath);
        const client = new Gio.SocketClient();
        const cancellable = this._cancellable;

        client.connect_async(address, cancellable, (c, res) => {
            let conn;
            try {
                conn = c.connect_finish(res);
            } catch (_e) {
                return;
            }

            const out = conn.get_output_stream();
            out.write_all_async(
                payloadBytes,
                GLib.PRIORITY_DEFAULT,
                cancellable,
                (stream, wres) => {
                    try {
                        stream.write_all_finish(wres);
                    } catch (_e) {
                        // Ignore peer disconnect
                    }
                    conn.close_async(GLib.PRIORITY_DEFAULT, null, (cn, cres) => {
                        try {
                            cn.close_finish(cres);
                        } catch (_e) {
                            // Ignore close errors
                        }
                    });
                }
            );
        });
    }
}
