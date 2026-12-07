import QtQuick 2.0
import Sailfish.Silica 1.0

Dialog {
    id: dialog
    property var app
    property bool loaded: false
    property string testResult: ""
    property bool testOk: false
    property bool testing: false

    canAccept: loaded && host.text !== "" && user.text !== "" && password.text !== ""

    Component.onCompleted: {
        app.loadConfig(function(cfg) {
            host.text = cfg.host
            port.text = cfg.port
            user.text = cfg.user
            password.text = cfg.password
            folder.text = cfg.folder
            deleteOnServer.checked = cfg.deleteOnServer
            loaded = true
        })
    }

    function current() {
        return {
            host: host.text.trim(),
            port: parseInt(port.text) || 993,
            user: user.text.trim(),
            password: password.text,
            folder: folder.text.trim() || "INBOX",
            deleteOnServer: deleteOnServer.checked
        }
    }

    onAccepted: {
        app.py.call("backend.save_config", [current()], function() {
            app.loadConfig(function() { app.check(true) })
        })
    }

    SilicaFlickable {
        anchors.fill: parent
        contentHeight: column.height + Theme.paddingLarge

        Column {
            id: column
            width: parent.width

            DialogHeader {
                acceptText: "Enregistrer"
                cancelText: "Annuler"
            }

            SectionHeader { text: "Boîte de réception des messages" }

            TextField {
                id: host
                width: parent.width
                label: "Serveur IMAP"
                placeholderText: "mail.infomaniak.com"
                inputMethodHints: Qt.ImhNoAutoUppercase | Qt.ImhNoPredictiveText | Qt.ImhUrlCharactersOnly
                EnterKey.onClicked: port.focus = true
            }
            TextField {
                id: port
                width: parent.width
                label: "Port (993 pour une connexion chiffrée)"
                inputMethodHints: Qt.ImhDigitsOnly
                validator: IntValidator { bottom: 1; top: 65535 }
                EnterKey.onClicked: user.focus = true
            }
            TextField {
                id: user
                width: parent.width
                label: "Identifiant (adresse e-mail)"
                inputMethodHints: Qt.ImhNoAutoUppercase | Qt.ImhNoPredictiveText | Qt.ImhEmailCharactersOnly
                EnterKey.onClicked: password.focus = true
            }
            PasswordField {
                id: password
                width: parent.width
                label: "Mot de passe"
                EnterKey.onClicked: folder.focus = true
            }
            TextField {
                id: folder
                width: parent.width
                label: "Dossier"
                placeholderText: "INBOX"
                inputMethodHints: Qt.ImhNoAutoUppercase | Qt.ImhNoPredictiveText
                EnterKey.onClicked: focus = false
            }

            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                text: dialog.testing ? "Test en cours…" : "Tester la connexion"
                enabled: !dialog.testing && host.text !== "" && user.text !== "" && password.text !== ""
                onClicked: {
                    dialog.testing = true
                    dialog.testResult = ""
                    app.py.call("backend.test_connection", [dialog.current()], function(result) {
                        dialog.testing = false
                        dialog.testOk = result.ok
                        dialog.testResult = result.ok ? "Connexion réussie." : result.error
                    })
                }
            }
            Item {
                visible: dialog.testResult !== ""
                width: 1
                height: Theme.paddingMedium
            }
            Label {
                visible: dialog.testResult !== ""
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * Theme.horizontalPageMargin
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                font.pixelSize: Theme.fontSizeSmall
                color: dialog.testOk ? Theme.highlightColor : Theme.errorColor
                text: dialog.testResult
                textFormat: Text.PlainText
            }

            SectionHeader { text: "Fonctionnement" }

            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * Theme.horizontalPageMargin
                wrapMode: Text.Wrap
                font.pixelSize: Theme.fontSizeSmall
                color: app.serviceState === "error" ? Theme.errorColor : Theme.highlightColor
                textFormat: Text.PlainText
                text: {
                    switch (app.serviceState) {
                    case "push": return "Service d'arrière-plan : connecté en push. Les messages arrivent dès leur dépôt."
                    case "poll": return "Service d'arrière-plan : " + app.serviceDetail
                    case "error": return "Service d'arrière-plan en erreur : " + app.serviceDetail
                    case "waiting": return "Service d'arrière-plan : en attente de la configuration du compte."
                    default: return "Service d'arrière-plan arrêté. Lancez-le avec : systemctl --user enable --now repondeur-daemon"
                    }
                }
            }
            Item { width: 1; height: Theme.paddingMedium }
            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * Theme.horizontalPageMargin
                wrapMode: Text.Wrap
                font.pixelSize: Theme.fontSizeSmall
                color: Theme.secondaryHighlightColor
                text: app.contactsStatus
                textFormat: Text.PlainText
            }
            Item { width: 1; height: Theme.paddingLarge }

            TextSwitch {
                id: deleteOnServer
                text: "Supprimer aussi l'e-mail sur le serveur"
                description: "Quand vous supprimez un message dans l'application, l'e-mail correspondant est effacé de la boîte."
            }
        }

        VerticalScrollDecorator {}
    }
}
