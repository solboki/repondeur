import QtQuick 2.0
import Sailfish.Silica 1.0
import QtMultimedia 5.6

Page {
    id: page
    property var app
    property string messageId
    property string number
    property string date
    property real duration
    property string transcript
    property string audio

    property string name: app ? (app.contactsVersion, app.displayName(number)) : ""
    property bool known: app ? (app.contactsVersion, number !== "" && app.contactName(number) !== "") : false

    Component.onCompleted: app.setRead(messageId, true)

    onStatusChanged: {
        if (status === PageStatus.Deactivating)
            player.pause()
    }

    MediaPlayer {
        id: player
        source: page.audio !== "" ? "file://" + page.audio : ""
        audioRole: MediaPlayer.MusicRole
        onStopped: seek(0)
    }

    SilicaFlickable {
        anchors.fill: parent
        contentHeight: column.height + Theme.paddingLarge

        PullDownMenu {
            MenuItem {
                text: "Supprimer"
                onClicked: {
                    var id = page.messageId
                    player.stop()
                    Remorse.popupAction(page, "Message supprimé", function() {
                        app.deleteMessage(id)
                        pageStack.pop()
                    })
                }
            }
            MenuItem {
                text: "Marquer comme non lu"
                onClicked: {
                    player.stop()
                    app.setRead(page.messageId, false)
                    pageStack.pop()
                }
            }
            MenuItem {
                visible: page.number !== ""
                text: "Envoyer un SMS"
                onClicked: app.sms(page.number)
            }
            MenuItem {
                visible: page.number !== ""
                text: "Rappeler"
                onClicked: app.dial(page.number)
            }
        }

        Column {
            id: column
            width: parent.width
            spacing: Theme.paddingMedium

            PageHeader {
                title: page.name
                description: page.known ? app.formatNumber(page.number) : ""
            }

            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * Theme.horizontalPageMargin
                wrapMode: Text.Wrap
                color: Theme.secondaryHighlightColor
                font.pixelSize: Theme.fontSizeSmall
                text: app.formatDate(page.date, true)
            }

            // Lecteur
            Item {
                width: parent.width
                height: Theme.itemSizeLarge

                IconButton {
                    id: playButton
                    anchors {
                        left: parent.left
                        leftMargin: Theme.horizontalPageMargin - Theme.paddingMedium
                        verticalCenter: parent.verticalCenter
                    }
                    enabled: page.audio !== ""
                    icon.source: player.playbackState === MediaPlayer.PlayingState
                                 ? "image://theme/icon-l-pause"
                                 : "image://theme/icon-l-play"
                    onClicked: {
                        if (player.playbackState === MediaPlayer.PlayingState)
                            player.pause()
                        else
                            player.play()
                    }
                }

                Slider {
                    id: slider
                    anchors {
                        left: playButton.right
                        right: parent.right
                        verticalCenter: parent.verticalCenter
                    }
                    leftMargin: Theme.paddingMedium
                    rightMargin: Theme.horizontalPageMargin
                    minimumValue: 0
                    maximumValue: Math.max(1, player.duration > 0 ? player.duration
                                                                    : page.duration * 1000)
                    stepSize: 100
                    valueText: app.formatDuration(value / 1000) + " / "
                               + app.formatDuration(maximumValue / 1000)
                    onDownChanged: if (!down) player.seek(value)
                }

                Binding {
                    target: slider
                    property: "value"
                    value: player.position
                    when: !slider.down
                }
            }

            SectionHeader { text: "Transcription" }

            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * Theme.horizontalPageMargin
                wrapMode: Text.Wrap
                color: page.transcript !== "" ? Theme.highlightColor : Theme.secondaryColor
                font.italic: page.transcript === ""
                text: page.transcript !== "" ? page.transcript : "Pas de transcription pour ce message."
                textFormat: Text.PlainText
            }

            Label {
                visible: page.transcript !== ""
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * Theme.horizontalPageMargin
                wrapMode: Text.Wrap
                font.pixelSize: Theme.fontSizeExtraSmall
                color: Theme.secondaryColor
                text: "Texte généré automatiquement par OVHcloud : il peut contenir des erreurs."
            }
        }

        VerticalScrollDecorator {}
    }
}
