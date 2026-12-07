import QtQuick 2.0
import Sailfish.Silica 1.0

Page {
    id: page
    property var app

    // Mode sélection : un appui coche ou décoche un message.
    property bool selecting: false
    property var selected: ({})
    property int selectedCount: 0
    property int selectionVersion: 0

    function startSelection(firstId) {
        selected = {}
        selectedCount = 0
        selecting = true
        if (firstId)
            toggle(firstId)
        selectionVersion++
    }

    function stopSelection() {
        selecting = false
        selected = {}
        selectedCount = 0
        selectionVersion++
    }

    function toggle(id) {
        if (selected[id]) {
            delete selected[id]
            selectedCount--
        } else {
            selected[id] = true
            selectedCount++
        }
        selectionVersion++
    }

    function selectAll() {
        var ids = app.allIds()
        selected = {}
        for (var i = 0; i < ids.length; i++)
            selected[ids[i]] = true
        selectedCount = ids.length
        selectionVersion++
    }

    function selectedIds() {
        return Object.keys(selected)
    }

    function applyRead(read) {
        app.setReadMany(selectedIds(), read)
        stopSelection()
    }

    function deleteSelected() {
        var ids = selectedIds()
        var text = ids.length > 1 ? ids.length + " messages supprimés" : "Message supprimé"
        stopSelection()
        Remorse.popupAction(page, text, function() { app.deleteMany(ids) })
    }

    function deleteAll() {
        var ids = app.allIds()
        Remorse.popupAction(page, "Tous les messages supprimés", function() { app.deleteMany(ids) })
    }

    onStatusChanged: {
        if (status === PageStatus.Deactivating && selecting)
            stopSelection()
    }

    SilicaListView {
        id: list
        anchors {
            fill: parent
            bottomMargin: panel.visibleSize
        }
        clip: panel.expanded
        model: app.messages

        PullDownMenu {
            busy: app.busy

            // Menu normal
            MenuItem {
                visible: !page.selecting
                text: "Paramètres"
                onClicked: pageStack.push(Qt.resolvedUrl("SettingsPage.qml"), { app: app })
            }
            MenuItem {
                visible: !page.selecting && list.count > 0
                text: "Tout supprimer"
                onClicked: page.deleteAll()
            }
            MenuItem {
                visible: !page.selecting && list.count > 0
                text: "Sélectionner"
                onClicked: page.startSelection("")
            }
            MenuItem {
                visible: !page.selecting && app.unread > 0
                text: "Tout marquer comme lu"
                onClicked: app.markAllRead()
            }
            MenuItem {
                visible: !page.selecting
                text: "Relever les messages"
                enabled: app.configured && !app.busy
                onClicked: app.check(true)
            }

            // Menu du mode sélection
            MenuItem {
                visible: page.selecting
                text: "Terminer la sélection"
                onClicked: page.stopSelection()
            }
            MenuItem {
                visible: page.selecting
                text: page.selectedCount === list.count ? "Tout désélectionner" : "Tout sélectionner"
                onClicked: {
                    if (page.selectedCount === list.count)
                        page.startSelection("")
                    else
                        page.selectAll()
                }
            }
        }

        header: Column {
            width: list.width
            PageHeader {
                title: page.selecting ? "Sélection" : "Répondeur"
                description: page.selecting
                             ? (page.selectedCount === 0 ? "Touchez les messages à sélectionner"
                                : page.selectedCount + (page.selectedCount > 1 ? " messages sélectionnés"
                                                                               : " message sélectionné"))
                             : app.busy ? "Relève en cours…"
                             : app.serviceState === "push" ? "Push actif"
                             : app.serviceState === "poll" ? "Relève chaque minute"
                             : app.serviceState === "error" ? "Service en erreur"
                             : app.configured ? "Service d'arrière-plan arrêté"
                             : ""
            }
            Label {
                id: errorLabel
                textFormat: Text.PlainText
                property string message: app.lastError !== "" ? app.lastError
                                       : app.serviceState === "error" ? app.serviceDetail : ""
                visible: message !== "" && !page.selecting
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * Theme.horizontalPageMargin
                wrapMode: Text.Wrap
                font.pixelSize: Theme.fontSizeSmall
                color: Theme.errorColor
                text: message
            }
            Item {
                visible: errorLabel.visible
                width: 1
                height: Theme.paddingMedium
            }
        }

        ViewPlaceholder {
            enabled: list.count === 0 && app.backendReady && !app.busy
            text: app.configured ? "Aucun message" : "Bienvenue"
            hintText: app.configured ? "Tirez vers le bas pour relever les messages"
                                     : "Tirez vers le bas et ouvrez les paramètres pour configurer le compte"
        }

        delegate: ListItem {
            id: item
            contentHeight: Theme.itemSizeLarge
            ListView.onRemove: animateRemoval(item)

            property string name: (app.contactsVersion, app.displayName(model.number))
            property bool isSelected: (page.selectionVersion, page.selecting && page.selected[model.id] === true)

            highlighted: down || menuOpen || isSelected
            menu: page.selecting ? null : itemMenu

            onClicked: {
                if (page.selecting) {
                    page.toggle(model.id)
                    return
                }
                pageStack.push(Qt.resolvedUrl("MessagePage.qml"), {
                    app: app,
                    messageId: model.id,
                    number: model.number,
                    date: model.date,
                    duration: model.duration,
                    transcript: model.transcript,
                    audio: model.audio
                })
            }

            Rectangle {
                id: dot
                width: Theme.paddingMedium
                height: width
                radius: width / 2
                color: Theme.highlightColor
                visible: !model.read
                anchors {
                    left: parent.left
                    leftMargin: (Theme.horizontalPageMargin - width) / 2
                    verticalCenter: parent.verticalCenter
                }
            }

            Column {
                anchors {
                    left: parent.left
                    leftMargin: Theme.horizontalPageMargin
                    right: parent.right
                    rightMargin: Theme.horizontalPageMargin
                    verticalCenter: parent.verticalCenter
                }

                Item {
                    width: parent.width
                    height: nameLabel.height
                    Label {
                        id: nameLabel
                        textFormat: Text.PlainText
                        anchors {
                            left: parent.left
                            right: dateLabel.left
                            rightMargin: Theme.paddingMedium
                        }
                        truncationMode: TruncationMode.Fade
                        text: item.name
                        font.bold: !model.read
                        color: item.highlighted ? Theme.highlightColor : Theme.primaryColor
                    }
                    Label {
                        id: dateLabel
                        anchors.right: parent.right
                        anchors.baseline: nameLabel.baseline
                        font.pixelSize: Theme.fontSizeExtraSmall
                        color: item.highlighted ? Theme.secondaryHighlightColor : Theme.secondaryColor
                        text: app.formatDate(model.date, false)
                    }
                }

                Item {
                    width: parent.width
                    height: previewLabel.height
                    Label {
                        id: previewLabel
                        textFormat: Text.PlainText
                        anchors {
                            left: parent.left
                            right: durationLabel.left
                            rightMargin: Theme.paddingMedium
                        }
                        truncationMode: TruncationMode.Fade
                        maximumLineCount: 1
                        font.pixelSize: Theme.fontSizeSmall
                        font.italic: model.transcript === ""
                        color: item.highlighted ? Theme.secondaryHighlightColor : Theme.secondaryColor
                        text: model.transcript !== "" ? model.transcript : "Pas de transcription"
                    }
                    Label {
                        id: durationLabel
                        anchors.right: parent.right
                        anchors.baseline: previewLabel.baseline
                        font.pixelSize: Theme.fontSizeExtraSmall
                        color: item.highlighted ? Theme.secondaryHighlightColor : Theme.secondaryColor
                        text: app.formatDuration(model.duration)
                    }
                }
            }

            Component {
                id: itemMenu
                ContextMenu {
                    MenuItem {
                        text: model.read ? "Marquer comme non lu" : "Marquer comme lu"
                        onClicked: app.setRead(model.id, !model.read)
                    }
                    MenuItem {
                        text: "Sélectionner"
                        onClicked: page.startSelection(model.id)
                    }
                    MenuItem {
                        visible: model.number !== ""
                        text: "Rappeler"
                        onClicked: app.dial(model.number)
                    }
                    MenuItem {
                        text: "Supprimer"
                        onClicked: {
                            var id = model.id
                            item.remorseDelete(function() { app.deleteMessage(id) })
                        }
                    }
                }
            }
        }

        VerticalScrollDecorator {}
    }

    // Actions sur la sélection
    DockedPanel {
        id: panel
        width: parent.width
        height: Theme.itemSizeLarge
        dock: Dock.Bottom
        open: page.selecting

        Row {
            anchors.centerIn: parent
            spacing: Theme.paddingMedium

            Button {
                text: "Lu"
                enabled: page.selectedCount > 0
                width: (page.width - 4 * Theme.paddingMedium) / 3.5
                onClicked: page.applyRead(true)
            }
            Button {
                text: "Non lu"
                enabled: page.selectedCount > 0
                width: (page.width - 4 * Theme.paddingMedium) / 3.5
                onClicked: page.applyRead(false)
            }
            Button {
                text: "Supprimer"
                enabled: page.selectedCount > 0
                width: (page.width - 4 * Theme.paddingMedium) * 1.5 / 3.5
                onClicked: page.deleteSelected()
            }
        }
    }
}
