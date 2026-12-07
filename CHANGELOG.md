# Changelog

## 1.4.0 (2026-12-07)

First published version. It gathers 1.2.9 and 1.3.0, which were not released separately.

### Sandbox

- **The background service runs in the Sailjail sandbox**, with the app's identity: it sees the app's data folder, the contacts and the network, and nothing else of your home folder.
- Both keep the `Privileged` permission: on Sailfish OS 5.2, `Contacts` alone does not give access to the contacts database (it is missing from the sandbox), as for Jolla's own Contacts, Messages and Phone apps.
- **New callers are named in notifications.** The service reads the contacts itself, instead of a list of names written by the app (`names.json`, now deleted).
- The IMAP password stays in the app's private folder. Other sandboxed apps cannot reach it. Sailfish Secrets was considered and left aside: its QML module cannot read a secret back, and it identifies a Python program as `/usr/bin/python3`, so any Python program allowed to use Secrets could read it. The home folder is already encrypted at rest.
- Notifications are sent through GLib (python3-gobject): the service's sandbox does not contain the `gdbus` program used before.
- The service watches itself and exits after 5 minutes without progress, so that systemd restarts it (systemd's own watchdog is not reachable from the sandbox).

### Security review

- **Forged voicemails are rejected.** Anyone could send an e-mail imitating the OVHcloud voicemail, with any caller number (shown with a contact's name) and any transcription. An e-mail is now accepted only if it comes from `no-reply@ovh.fr` and the receiving server's DMARC verdict for `ovh.fr` is "pass". Rejected e-mails are logged in `service.log`.
- **Transcriptions and server messages are shown as plain text.** Before, HTML in a transcription was rendered, and an `<img>` tag made the phone load a remote image when the message was opened.
- If the server renumbers the mailbox (UIDVALIDITY change), messages are no longer duplicated, and deleting a message can no longer delete another e-mail on the server.
- The list of ignored e-mails no longer grows forever. E-mails over 20 MB are ignored.
- The app no longer shows "Push actif" for a service that was killed: the service reports every minute that it is alive.
- Unused notification code removed.

### Icon and packaging

- New icon (drop cut out from the author's drawing).
- Sources on GitHub; the RPM is built by GitHub Actions and a version tag publishes the Release.

## 1.2.8 (2026-11-06)

Development versions 1.0.0 to 1.2.8, not published. The detailed history, in French, is in the changelog of `rpm/repondeur.spec`.

- Message list, player, transcription, contact names read from the Sailfish contacts database.
- Mark as read or unread, multiple selection, delete all, delete on the server too.
- Background service in push mode (IMAP IDLE): reconnects after sleep and on network changes, systemd watchdog, stack dump on SIGUSR1.
- Notifications in the SMS category: banner, sound and LED.
