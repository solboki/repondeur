%{!?_userunitdir: %global _userunitdir /usr/lib/systemd/user}
Name:       repondeur
Summary:    Messagerie vocale visuelle pour Sailfish OS (répondeur OVHcloud)
Version:    1.4.0
Release:    %{?release_override}%{!?release_override:1}
License:    GPLv3
BuildArch:  noarch
Source0:    %{name}-%{version}.tar.gz
Requires:   sailfishsilica-qt5
Requires:   pyotherside-qml-plugin-python3-qt5
Requires:   python3-base
Requires:   sailjail
Requires:   python3-gobject
AutoReqProv: no

# Paquet sans code compilé : pas de post-traitement ni de précompilation
# Python (le Python du téléphone produira ses propres fichiers .pyc).
%global __os_install_post %{nil}
%global __brp_python_bytecompile %{nil}
%global debug_package %{nil}

%description
Relève par IMAP les messages vocaux envoyés par e-mail par le répondeur
OVHcloud, retrouve l'appelant dans le carnet d'adresses, lit le message
audio et affiche sa transcription.

%prep
%setup -q

%build

%install
install -d %{buildroot}%{_datadir}/%{name}/qml/pages
install -d %{buildroot}%{_datadir}/%{name}/python
install -m 644 qml/repondeur.qml %{buildroot}%{_datadir}/%{name}/qml/
install -m 644 qml/pages/*.qml %{buildroot}%{_datadir}/%{name}/qml/pages/
install -m 644 python/backend.py python/daemon.py %{buildroot}%{_datadir}/%{name}/python/
# The service's sandbox only sees /usr/share/repondeur-daemon.
install -d %{buildroot}%{_datadir}/%{name}-daemon
install -m 644 python/backend.py python/daemon.py %{buildroot}%{_datadir}/%{name}-daemon/
install -D -m 644 systemd/repondeur-daemon.service %{buildroot}%{_userunitdir}/repondeur-daemon.service
install -D -m 644 systemd/repondeur-daemon.desktop %{buildroot}%{_datadir}/applications/repondeur-daemon.desktop
install -d %{buildroot}%{_userunitdir}/user-session.target.wants
ln -s ../repondeur-daemon.service %{buildroot}%{_userunitdir}/user-session.target.wants/repondeur-daemon.service
install -D -m 644 dbus/fr.solodki.repondeur.service %{buildroot}%{_datadir}/dbus-1/services/fr.solodki.repondeur.service
install -D -m 644 repondeur.desktop %{buildroot}%{_datadir}/applications/%{name}.desktop
for s in 86 108 128 172; do
    install -D -m 644 icons/$s.png %{buildroot}%{_datadir}/icons/hicolor/${s}x${s}/apps/%{name}.png
done

%post
# Relance le service pour l'utilisateur connecté, si l'outil est disponible.
if command -v systemctl-user >/dev/null 2>&1; then
    systemctl-user daemon-reload >/dev/null 2>&1 || :
    systemctl-user restart repondeur-daemon.service >/dev/null 2>&1 || :
fi
exit 0

%preun
if [ "$1" -eq 0 ] && command -v systemctl-user >/dev/null 2>&1; then
    systemctl-user stop repondeur-daemon.service >/dev/null 2>&1 || :
fi
exit 0

%files
%{_datadir}/%{name}
%{_datadir}/%{name}-daemon
%{_datadir}/applications/%{name}.desktop
%{_datadir}/icons/hicolor/*/apps/%{name}.png
%{_userunitdir}/repondeur-daemon.service
%{_datadir}/applications/repondeur-daemon.desktop
%{_userunitdir}/user-session.target.wants/repondeur-daemon.service
%{_datadir}/dbus-1/services/fr.solodki.repondeur.service

%changelog
* Mon Dec 07 2026 Boris Solodki <solboki@solodki.fr> - 1.4.0-1
- Bac à sable : le service d'arrière-plan tourne désormais dans Sailjail,
  avec la même identité que l'application (dossier de données partagé).
- Le service lit lui-même le carnet d'adresses : nom des nouveaux appelants
  dans les notifications ; names.json supprimé.
- Chien de garde interne (le socket systemd est inaccessible depuis le bac à sable).
- Profil du service dans /usr/share/applications : sailjaild peut demander
  l'accord de l'utilisateur ; code du service dans /usr/share/repondeur-daemon,
  seul dossier que son bac à sable voit. Privileged conservé (appli et service) :
  sans lui, la base des contacts est absente du bac à sable.
- Notifications envoyées par GLib (python3-gobject) : le bac à sable du
  service ne contient pas le programme gdbus.
* Mon Dec 07 2026 Boris Solodki <solboki@solodki.fr> - 1.3.0-1
- Sécurité : les faux messages vocaux (e-mails imitant OVHcloud) sont rejetés
  grâce au contrôle DMARC du serveur de réception.
- Sécurité : transcriptions et messages du serveur affichés en texte brut
  (plus de chargement d'images distantes).
- Renumérotation de la boîte (UIDVALIDITY) gérée : pas de doublon, pas de
  suppression du mauvais e-mail sur le serveur.
- Liste des e-mails ignorés élaguée ; e-mails de plus de 20 Mo ignorés.
- L'état du service n'affiche plus « Push actif » quand il a été arrêté.
* Mon Dec 07 2026 Boris Solodki <solboki@solodki.fr> - 1.2.9-1
- Nouvelle icône (goutte détourée du dessin de l'auteur).
* Fri Nov 06 2026 Boris Solodki <solboki@solodki.fr> - 1.2.8-1
- Une seule notification (bannière, son, lumière) : vibration retirée pour éviter le décalage.
* Fri Nov 06 2026 Boris Solodki <solboki@solodki.fr> - 1.2.7-1
- Les deux notifications partent en parallèle : son, bannière et vibration ensemble.
* Fri Nov 06 2026 Boris Solodki <solboki@solodki.fr> - 1.2.6-1
- Notification SMS sans effet imposé (bannière, son, lumière) et notification
  « sms.preview » sans texte pour la vibration.
* Fri Nov 06 2026 Boris Solodki <solboki@solodki.fr> - 1.2.5-1
- Une seule notification SMS avec les effets « sms_exists » et « sms » :
  son, lumière et vibration, une bannière.
* Fri Nov 06 2026 Boris Solodki <solboki@solodki.fr> - 1.2.4-1
- Une seule bannière sonore : entrée durable sans catégorie, donc silencieuse.
* Fri Nov 06 2026 Boris Solodki <solboki@solodki.fr> - 1.2.3-1
- Notifications : bannière « sms.preview » sonore + entrée durable, comme Messages.
* Fri Nov 06 2026 Boris Solodki <solboki@solodki.fr> - 1.2.2-1
- Plus de recherche par expéditeur (index serveur en retard) : lecture des en-têtes.
- Reconnexion immédiate lors d'un changement de réseau (Wi-Fi / 4G).
* Fri Nov 06 2026 Boris Solodki <solboki@solodki.fr> - 1.2.1-1
- Service : détection des connexions mortes, chien de garde systemd,
  vidage de pile sur SIGUSR1 pour le diagnostic.
- Notifications classées comme SMS, avec son et allumage de l'écran.
* Fri Nov 06 2026 Boris Solodki <solboki@solodki.fr> - 1.2.0-1
- Mode sélection : marquer comme lu, non lu ou supprimer plusieurs messages.
- Tout marquer comme lu, tout supprimer, marquer comme non lu depuis la fiche.
- Nouvelle icône.
* Fri Nov 06 2026 Boris Solodki <solboki@solodki.fr> - 1.1.4-1
- Autorisation Privileged : accès au dossier protégé des contacts.
* Fri Nov 06 2026 Boris Solodki <solboki@solodki.fr> - 1.1.3-1
- Noms des contacts lus directement dans la base SQLite de Sailfish.
* Fri Nov 06 2026 Boris Solodki <solboki@solodki.fr> - 1.1.2-1
- Lecture du carnet d'adresses par Repeater, diagnostic détaillé.
- Journal du service également écrit dans service.log.
* Fri Nov 06 2026 Boris Solodki <solboki@solodki.fr> - 1.1.1-1
- Noms des contacts : table construite depuis le carnet d'adresses, diagnostic
  dans les paramètres. Journal du service plus détaillé.
* Fri Nov 06 2026 Boris Solodki <solboki@solodki.fr> - 1.1.0-1
- Service d'arrière-plan permanent en push (IMAP IDLE), notifications avec
  nom de l'appelant et transcription, ouverture de l'application au toucher.
* Fri Nov 06 2026 Boris Solodki <solboki@solodki.fr> - 1.0.2-1
- Correction : mot réservé « long » refusé par le moteur JavaScript de Sailfish.

* Fri Nov 06 2026 Boris Solodki <solboki@solodki.fr> - 1.0.1-1
- Chargement tolérant des modules Sailfish : plus d'écran blanc si l'un manque.

* Fri Nov 06 2026 Boris Solodki <solboki@solodki.fr> - 1.0.0-1
- Première version : relève IMAP, carnet d'adresses, lecteur audio, transcription.
