import QtQuick 2.0
import Sailfish.Silica 1.0
import "pages"

ApplicationWindow {
    id: app

    property bool backendReady: false
    property bool configured: false
    property bool busy: false
    property int unread: 0
    property string serviceState: "stopped"
    property string serviceDetail: ""
    property real indexStamp: 0
    readonly property bool serviceRunning: serviceState === "push" || serviceState === "poll"
    property string lastError: ""
    property var lastCheck: null

    // Référence explicite : « app: app » se désignerait lui-même dans MainPage.
    readonly property var appWindow: app
    initialPage: Component { MainPage { app: appWindow } }
    allowedOrientations: defaultAllowedOrientations

    cover: Component {
        CoverBackground {
            Column {
                anchors.centerIn: parent
                width: parent.width - 2 * Theme.paddingLarge
                spacing: Theme.paddingSmall

                Label {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: app.unread
                    font.pixelSize: Theme.fontSizeHuge
                    color: app.unread > 0 ? Theme.highlightColor : Theme.secondaryColor
                }
                Label {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.Wrap
                    font.pixelSize: Theme.fontSizeSmall
                    color: Theme.secondaryColor
                    text: app.busy ? "Relève…"
                                   : (app.unread > 1 ? "messages non lus"
                                                     : "message non lu")
                }
            }
            CoverActionList {
                enabled: app.configured
                CoverAction {
                    iconSource: "image://theme/icon-cover-refresh"
                    onTriggered: app.check(false)
                }
            }
        }
    }

    ListModel { id: messagesModel }
    property alias messages: messagesModel

    // Modules propres à Sailfish, chargés un par un : si l'un manque ou
    // diffère sur le téléphone, l'application démarre quand même et l'indique.
    property var py: null
    property var people: null
    property var dbusAdaptor: null
    // Table « 9 derniers chiffres » -> nom, construite en parcourant le carnet.
    property var contactIndex: ({})
    property int contactsVersion: 0
    property bool contactsReady: contactsVersion > 0
    property string contactsStatus: "Carnet d'adresses en cours de chargement…"

    function numberKey(number) {
        var digits = String(number || "").replace(/[^0-9]/g, "")
        return digits.length >= 9 ? digits.slice(-9) : digits
    }

    // Parcourt le carnet par un Repeater : cela fonctionne quel que soit
    // le détail de l'interface du modèle de contacts de Sailfish.
    Item {
        visible: false
        Repeater {
            id: contactRows
            model: app.people
            delegate: Item {
                property string label: model.displayLabel || ""
                property var numbers: model.phoneNumbers
                property var person: model.person
            }
            onCountChanged: contactTimer.restart()
        }
    }

    Timer {
        id: contactTimer
        interval: 500
        onTriggered: app.buildContactIndex()
    }

    function listOf(value) {
        if (!value)
            return []
        if (value.length !== undefined)
            return value
        if (value.count !== undefined && value.get) {
            var out = []
            for (var i = 0; i < value.count; i++)
                out.push(value.get(i))
            return out
        }
        return []
    }

    function phoneStrings(row) {
        var result = []
        var direct = listOf(row.numbers)
        for (var i = 0; i < direct.length; i++)
            result.push(typeof direct[i] === "string" ? direct[i]
                        : (direct[i].normalizedNumber || direct[i].number || ""))
        if (result.length === 0 && row.person) {
            var details = listOf(row.person.phoneDetails)
            for (var j = 0; j < details.length; j++)
                result.push(details[j].normalizedNumber || details[j].number || "")
        }
        return result
    }

    // Méthode principale : lecture directe de la base des contacts par Python.
    property bool contactsFromDb: false
    property string dbContactsStatus: ""

    function loadContacts() {
        if (!backendReady)
            return
        py.call("backend.read_contacts", [], function(result) {
            dbContactsStatus = result.status
            if (Object.keys(result.names).length > 0) {
                contactsFromDb = true
                contactIndex = result.names
                contactsStatus = result.status
                contactsVersion++
                shareNames()
            } else {
                contactsFromDb = false
                console.log(result.status)
                buildContactIndex()
            }
        })
    }

    // Méthode de secours : modèle de contacts de Sailfish.
    function buildContactIndex() {
        if (contactsFromDb)
            return
        if (!people) {
            contactsStatus = dbContactsStatus !== "" ? dbContactsStatus
                           : "Module du carnet d'adresses indisponible."
            return
        }
        var map = {}
        var rows = contactRows.count
        var named = 0
        var numbers = 0
        try {
            for (var i = 0; i < rows; i++) {
                var row = contactRows.itemAt(i)
                if (!row)
                    continue
                var label = row.label || (row.person ? row.person.displayLabel : "")
                if (!label)
                    continue
                named++
                var phones = phoneStrings(row)
                for (var j = 0; j < phones.length; j++) {
                    var key = numberKey(phones[j])
                    if (key.length >= 9 && !map[key]) {
                        map[key] = label
                        numbers++
                    }
                }
            }
            contactsStatus = (dbContactsStatus !== "" ? dbContactsStatus + " Secours : " : "")
                           + "carnet d'adresses : " + rows + " fiches lues, " + named
                           + " avec un nom, " + numbers + " numéros reconnus"
                           + (people.populated === false ? " (chargement en cours)." : ".")
        } catch (e) {
            contactsStatus = "Lecture du carnet d'adresses impossible : " + e
        }
        console.log(contactsStatus)
        contactIndex = map
        contactsVersion++
        shareNames()
    }

    function createOptional(source, label) {
        try {
            return Qt.createQmlObject(source, app, label)
        } catch (e) {
            var msg = (e.qmlErrors && e.qmlErrors.length) ? e.qmlErrors[0].message : String(e)
            console.log("Module indisponible (" + label + ") : " + msg)
            return null
        }
    }

    function contactName(number) {
        if (!number)
            return ""
        var name = contactIndex[numberKey(number)]
        if (name)
            return name
        if (!people)
            return ""
        try {
            var person = people.personByPhoneNumber(number, true)
            return person && person.displayLabel ? person.displayLabel : ""
        } catch (e) {
            return ""
        }
    }

    function formatNumber(number) {
        if (!number)
            return ""
        if (number.indexOf("+33") === 0 && number.length === 12) {
            var n = "0" + number.substring(3)
            return n.replace(/(\d{2})(?=\d)/g, "$1 ")
        }
        return number
    }

    function displayName(number) {
        if (!number)
            return "Numéro masqué"
        var name = contactName(number)
        return name !== "" ? name : formatNumber(number)
    }

    function formatDuration(seconds) {
        var s = Math.round(seconds)
        var m = Math.floor(s / 60)
        s = s % 60
        return m + ":" + (s < 10 ? "0" : "") + s
    }

    function formatDate(iso, longFormat) {
        if (!iso)
            return ""
        var d = new Date(iso)
        var now = new Date()
        var today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
        var day = new Date(d.getFullYear(), d.getMonth(), d.getDate())
        var diff = Math.round((today - day) / 86400000)
        var time = Qt.formatTime(d, "HH:mm")
        if (longFormat) {
            var text = Qt.formatDate(d, "dddd d MMMM yyyy")
            return text.charAt(0).toUpperCase() + text.slice(1) + " à " + time
        }
        if (diff === 0)
            return time
        if (diff === 1)
            return "Hier " + time
        if (diff < 7)
            return Qt.formatDate(d, "ddd") + " " + time
        if (d.getFullYear() === now.getFullYear())
            return Qt.formatDate(d, "d MMM")
        return Qt.formatDate(d, "dd/MM/yyyy")
    }

    function reload() {
        if (!backendReady)
            return
        py.call("backend.list_messages", [], function(list) {
            messagesModel.clear()
            var count = 0
            for (var i = 0; i < list.length; i++) {
                messagesModel.append(list[i])
                if (!list[i].read)
                    count++
            }
            unread = count
            shareNames()
        })
    }

    // Transmet au service d'arrière-plan les noms des contacts connus,
    // pour qu'il les affiche dans les notifications.
    function shareNames() {
        if (!backendReady || !contactsReady)
            return
        var names = {}
        var found = false
        for (var i = 0; i < messagesModel.count; i++) {
            var number = messagesModel.get(i).number
            var name = contactName(number)
            if (number && name) {
                names[number] = name
                found = true
            }
        }
        if (found)
            py.call("backend.save_names", [names])
    }

    function poll() {
        if (!backendReady)
            return
        py.call("backend.get_status", [], function(status) {
            serviceState = status.state
            serviceDetail = status.detail
        })
        py.call("backend.index_stamp", [], function(stamp) {
            if (stamp !== indexStamp) {
                indexStamp = stamp
                reload()
            }
        })
    }

    function loadConfig(callback) {
        py.call("backend.get_config", [], function(cfg) {
            configured = cfg.host !== "" && cfg.user !== "" && cfg.password !== ""
            if (callback)
                callback(cfg)
        })
    }

    function check(manual) {
        if (!backendReady || busy || !configured)
            return
        busy = true
        py.call("backend.check_mail", [], function(result) {
            busy = false
            lastCheck = new Date()
            lastError = result.ok ? "" : result.error
            poll()
        })
    }

    function setRead(id, read) {
        setReadMany([id], read)
    }

    function setReadMany(ids, read) {
        var wanted = {}
        for (var k = 0; k < ids.length; k++)
            wanted[ids[k]] = true
        var count = 0
        for (var i = 0; i < messagesModel.count; i++) {
            var m = messagesModel.get(i)
            if (wanted[m.id] && m.read !== read)
                messagesModel.setProperty(i, "read", read)
            if (!messagesModel.get(i).read)
                count++
        }
        unread = count
        py.call("backend.set_read_many", [ids, read])
    }

    function markAllRead() {
        setReadMany(allIds(), true)
    }

    function allIds() {
        var ids = []
        for (var i = 0; i < messagesModel.count; i++)
            ids.push(messagesModel.get(i).id)
        return ids
    }

    function deleteMessage(id) {
        deleteMany([id])
    }

    function deleteMany(ids) {
        var wanted = {}
        for (var k = 0; k < ids.length; k++)
            wanted[ids[k]] = true
        for (var i = messagesModel.count - 1; i >= 0; i--) {
            if (wanted[messagesModel.get(i).id]) {
                if (!messagesModel.get(i).read)
                    unread--
                messagesModel.remove(i)
            }
        }
        py.call("backend.delete_messages", [ids], function(result) {
            if (!result.ok)
                lastError = result.error
        })
    }

    function dial(number) {
        Qt.openUrlExternally("tel:" + number)
    }

    function sms(number) {
        Qt.openUrlExternally("sms:" + number)
    }

    // Le service d'arrière-plan relève les messages ; l'interface surveille
    // simplement l'index et l'état du service tant qu'elle est au premier plan.
    Timer {
        interval: 3000
        running: app.backendReady && Qt.application.state === Qt.ApplicationActive
        repeat: true
        triggeredOnStart: true
        onTriggered: app.poll()
    }

    Connections {
        target: Qt.application
        onStateChanged: {
            if (Qt.application.state !== Qt.ApplicationActive)
                return
            app.loadContacts()
            if (!app.serviceRunning)
                app.check(false)
        }
    }

    Component.onCompleted: {
        people = createOptional('import org.nemomobile.contacts 1.0; PeopleModel { '
                                + 'filterType: PeopleModel.FilterAll; '
                                + 'requiredProperty: PeopleModel.PhoneNumberRequired }', "contacts")
        if (!people)
            people = createOptional('import org.nemomobile.contacts 1.0; PeopleModel { '
                                    + 'filterType: PeopleModel.FilterAll }', "contacts-simple")
        if (people) {
            try { people.populatedChanged.connect(contactTimer.restart) } catch (e) {}
            contactTimer.restart()
        }
        // Permet à la notification d'ouvrir l'application.
        dbusAdaptor = createOptional('import Nemo.DBus 2.0; DBusAdaptor { '
                                     + 'service: "fr.solodki.repondeur"; path: "/"; '
                                     + 'iface: "fr.solodki.repondeur"; '
                                     + 'xml: \'<interface name="fr.solodki.repondeur">'
                                     + '<method name="open"/></interface>\'; '
                                     + 'function open() { app.activate(); app.poll() } }',
                                     "dbus")
        py = createOptional('import io.thp.pyotherside 1.5; Python {}', "pyotherside")
        if (!py) {
            lastError = "Le composant PyOtherSide est introuvable. Installez le paquet "
                      + "pyotherside-qml-plugin-python3-qt5 puis relancez l'application."
            return
        }
        py.error.connect(function(traceback) {
            console.log("Python : " + traceback)
            busy = false
            lastError = "Erreur interne : " + traceback.split("\n").filter(function(l) {
                return l.trim() !== "" }).pop()
        })
        py.addImportPath(Qt.resolvedUrl("../python"))
        py.importModule("backend", function() {
            backendReady = true
            loadContacts()
            loadConfig(function() {
                poll()
                py.call("backend.get_status", [], function(status) {
                    if (status.state !== "push" && status.state !== "poll")
                        check(false)
                })
            })
        })
    }
}
