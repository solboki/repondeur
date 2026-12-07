# Changelog

## 1.2.9 (2026-12-07)

First published version.

- New icon (drop cut out from the author's drawing).
- Sources on GitHub; the RPM is built by GitHub Actions and a version tag publishes the Release.

## 1.2.8 (2026-11-06)

Development versions 1.0.0 to 1.2.8, not published. The detailed history, in French, is in the changelog of `rpm/repondeur.spec`.

- Message list, player, transcription, contact names read from the Sailfish contacts database.
- Mark as read or unread, multiple selection, delete all, delete on the server too.
- Background service in push mode (IMAP IDLE): reconnects after sleep and on network changes, systemd watchdog, stack dump on SIGUSR1.
- Notifications in the SMS category: banner, sound and LED.
