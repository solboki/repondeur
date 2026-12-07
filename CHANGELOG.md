# Changelog

## 1.3.0 (unreleased)

Security review.

- **Forged voicemails are rejected.** Anyone could send an e-mail imitating the OVHcloud voicemail, with any caller number (shown with a contact's name) and any transcription. An e-mail is now accepted only if it comes from `no-reply@ovh.fr` and the receiving server's DMARC verdict for `ovh.fr` is "pass". Rejected e-mails are logged in `service.log`.
- **Transcriptions and server messages are shown as plain text.** Before, HTML in a transcription was rendered, and an `<img>` tag made the phone load a remote image when the message was opened.
- If the server renumbers the mailbox (UIDVALIDITY change), messages are no longer duplicated, and deleting a message can no longer delete another e-mail on the server.
- The list of ignored e-mails no longer grows forever. E-mails over 20 MB are ignored.
- The app no longer shows "Push actif" for a service that was killed: the service reports every minute that it is alive.
- Unused notification code removed.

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
