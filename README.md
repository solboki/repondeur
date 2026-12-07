# Répondeur

<img src="icons/256.png" width="128" align="right" alt="">

Répondeur is a visual voicemail for Sailfish OS. It lists your voice messages with the caller's name from your contacts. You can play each message, read its transcription, call back or reply by SMS.

This project was vibe-coded with Claude Opus 5.5. It was written for personal use and its interface is in French only.

## Why

French mobile operators offer visual voicemail only through their Android and iOS apps, which do not work on Sailfish OS, even under Android App Support. Répondeur takes another route: the voicemail is not your operator's but an OVHcloud VoIP line's, and OVHcloud sends every message by e-mail.

## How it works

1. Your mobile line forwards unanswered, busy and unreachable calls to an OVHcloud VoIP line (the cheapest "Découverte" offer is enough, no hardware needed). With most French operators, the code is `**004*<VoIP number>#`.
2. The OVHcloud voicemail of that line sends each message by e-mail, with the MP3 attached and an automatic transcription, to a mailbox you dedicate to it.
3. Répondeur reads that mailbox over IMAP. It recognises OVHcloud voicemail e-mails by their `X-Ovh-Template: telephony/voicemailNewMessage` header and ignores everything else.

Since anyone can send an e-mail that looks like an OVHcloud voicemail, Répondeur also checks where it comes from. The sender must be `no-reply@ovh.fr` and the DMARC verdict for `ovh.fr`, written by your mail server in an `Authentication-Results` header, must be "pass". Other e-mails are ignored and logged. The server's name is set by `trustedAuthServ` in `config.json` (default `mx.infomaniak.com`, for Infomaniak). With another provider, look up the name at the start of its `Authentication-Results` headers.

A background service stays connected to the mailbox with IMAP IDLE: the server tells it as soon as an e-mail arrives. The message is downloaded at once and a notification is shown, with the caller's name and the beginning of the transcription. The notification uses the SMS category, so it gets the same sound and LED as your text messages. If the server does not support IDLE, the service checks every minute.

The service reconnects by itself after the phone wakes up, when the network changes (Wi-Fi to mobile data and back) or when the server has been silent for too long. A systemd watchdog restarts it if it ever hangs.

## Features

- Message list with unread markers, date, duration and the start of the transcription
- Player with a position slider, full transcription
- Call back, send an SMS
- Mark as read or unread, select several messages, delete (with a delay to undo)
- Optionally deletes the e-mail on the server too
- Unread count and a refresh action on the app cover

## Installing

Download `repondeur-<version>-1.noarch.rpm` from the [Releases](https://github.com/solboki/repondeur/releases) page, copy it to the phone, then in a terminal:

```
devel-su pkcon install-local repondeur-<version>-1.noarch.rpm
```

It needs `sailfishsilica-qt5`, `pyotherside-qml-plugin-python3-qt5` and `python3-base`, which Sailfish OS usually already has.

Open the app, pull down to **Paramètres** and enter the mailbox: IMAP server, port (993), login, password and folder. **Tester la connexion** checks them. The background service starts with the phone; if it is not running:

```
systemctl --user enable --now repondeur-daemon
```

## Files and troubleshooting

Data is kept in `~/.local/share/fr.solodki/repondeur/`: settings (the IMAP password is stored there in clear text; other sandboxed apps cannot reach this folder, and the home folder of Sailfish OS is encrypted at rest), the message index, the MP3 files and the service log `service.log`.

```
systemctl --user status repondeur-daemon
tail -f ~/.local/share/fr.solodki/repondeur/service.log
systemctl --user kill -s USR1 repondeur-daemon   # write the service's stack to service.log
python3 /usr/share/repondeur-daemon/daemon.py --test-notification
```

Both the app and the background service run in the Sailjail sandbox, with the same identity (`fr.solodki` / `repondeur`) and the `Internet`, `Contacts`, `Privileged` and `Audio` permissions (the service has no `Audio`). `Privileged` is needed to read the contacts database, as for Jolla's own apps; it also opens the other protected data of the phone (messages, call history), which Répondeur does not read. Outside of these, they only see their own data folder and the network. The service's sandbox profile is `/usr/share/applications/repondeur-daemon.desktop` (hidden from the app grid); on first start, Sailfish asks you to allow it.

## Building

`./make-dist.sh` builds the RPM and the source archive in `dist/` on Debian or Ubuntu (`sudo apt install rpm`). GitHub Actions runs it on every push; a `vX.Y.Z` tag publishes a Release with the matching `CHANGELOG.md` section as notes.

The app icons come from `icons/source.jpg`: `python3 tools/make-icons.py icons/source.jpg icons` (needs Pillow).

## License

GPL-3.0. See [LICENSE](LICENSE).
