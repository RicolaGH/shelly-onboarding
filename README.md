# shelly-onboarding
HASS App for semi-automatical on boarding of new shellies by ricola

## [SmartHomeMaster · Service-Zentrale 0.8.0](portal/README.md)

Kunden und Standorte unabhängig von Home Assistant verwalten. Unter Windows das vollständige Projekt entpacken und `portal/Start.cmd` starten. [Einrichtung und erster Standort](portal/README.md).

[Gerätestandards für Rollläden, Dimmer und Rauchmelder](HAUSPLAN.md#gerätevorgaben) · Planung und Freigabe mit Einzelwerten pro Gerät. [Soll-Ist-Vergleich](HAUSPLAN.md#soll-ist-vergleich) mit Simulation und lesender Geräteprüfung. Die neuen Felder werden nicht auf echte Geräte geschrieben.

[Entwicklungsplan und Abnahmekriterien](ROADMAP.md)

## Shelly Onboarding 0.8.0

[Standortpasswort einrichten und testen](HAUSPLAN.md#gerätesicherheit) · Aktivierung erst nach manueller Kopplung. Bestehende Geräte werden einzeln umgestellt. Die Hardwareabnahme ist noch offen.

[Mobile Plugs und Displays planen](HAUSPLAN.md#mobile-plugs-und-displays) · Vor der ersten Freigabe mit neuen Gerätetypen die HA-App am Standort aktualisieren und abgleichen.

Der optionale [Hauskonfigurator](HAUSPLAN.md) verbindet einen privaten GitHub-Hausplan mit der lokalen Einrichtung. Räume, Geräte und Kanäle lassen sich auch vor der HA-Installation planen.

Home-Assistant-OS-App zur lokalen Shelly-Einrichtung per RPC und MQTT. Unterstützt bisherige Plugs, Shelly 2PM Gen4, Shelly Pro Dimmer 1PM und 2PM sowie Shelly Plus Smoke (SNSN-0031Z). Die MQTT-Integration in Home Assistant und ein erreichbarer Broker werden vorausgesetzt.

| Gerät | Einrichtung | Primärentitäten |
| --- | --- | --- |
| Shelly Plug | Werks-WLAN oder Ziel-IP | Ein Schalter |
| Shelly 2PM Gen4 | Werks-WLAN oder Ziel-IP im IP-Modus | Zwei Schalter oder ein Rollo |
| Shelly Pro Dimmer 1PM und 2PM | Werks-WLAN oder Ziel-IP per WLAN oder Ethernet | Ein oder zwei dimmbare Lichter |
| Shelly Plus Smoke | Im Setup-Modus über Werks-WLAN oder Ziel-IP | Rauchalarm und Batterie |

Beim 2PM Gen4 vor der Einrichtung die zum angeschlossenen Verbraucher passende Betriebsart wählen. Ein Wechsel löst einen Geräteneustart aus. Motor- und Dimmerkalibrierungen werden separat am Gerät ausgeführt. Beim Pro Dimmer am Ethernet „Über Ziel-IP einrichten“ wählen, private IP und MAC eintragen und „Gerät prüfen“ wählen.

Beim Plus Smoke den Setup-Modus durch dreimaliges kurzes Drücken aktivieren. Wenn der Melder einschläft, erneut aufwecken und „Fortsetzen“ wählen. Firmware separat am Gerät aktualisieren. Die App prüft echte MQTT-Zustände für Rauch und Batterie und legt eine Entität „Letzte Meldung“ an. Als Meldefrist sind 72 Stunden voreingestellt. Der Melder wird im Betrieb nicht abgefragt. Die physische Testfunktion bitte separat prüfen.

## Installation

**Lokal aus dem ZIP:** Archiv auf dem PC entpacken und den gesamten Ordner `shelly_onboarding` in die HA-Freigabe `addons` kopieren. Auf HA OS liegt danach `/addons/shelly_onboarding/config.yaml`. In Einstellungen → Apps → App-Store das Menü öffnen, nach Updates suchen bzw. den Store neu laden. Unter „Lokale Apps“ Shelly Onboarding installieren. Der erste Build benötigt Internetzugang für das Basisimage und die Python-Abhängigkeiten.

**Als GitHub-Repository:** Den Inhalt des Archivs mit `repository.yaml` im Repository-Stamm auf dem Standardbranch bereitstellen. Repository-URL in Einstellungen → Apps → App-Store → Repositories eintragen. Der Supervisor muss das Repository lesen können. Unterstützte Build-Ziele sind aarch64 und amd64.

## Profil und erstes Gerät

1. In der App-Konfiguration die dedizierte WLAN-Schnittstelle, Ziel-SSID und WLAN-Passwort setzen. Der automatische Modus setzt eine primäre Ethernet-Verbindung, einen freien WLAN-Adapter, eine freie Route zu 192.168.33.0/24 und ein Werks-WLAN in Reichweite voraus. Nur der gewählte Adapter wird temporär konfiguriert. Nach dem Vorgang wird seine Werksnetzverbindung deaktiviert. Bei Installationen ohne freien Adapter kann ein bereits im Zielnetz eingebuchter Plug über seine private IPv4 und die bestätigte MAC eingerichtet werden.
2. Broker als DNS-Name:Port, MQTT-Gerätebenutzer und Passwort eintragen. Die Standardports sind 1883 ohne Verschlüsselung und 8883 mit Verschlüsselung (TLS). Für eigene CA „user_ca.pem“ wählen und das öffentliche CA-Zertifikat mit echten Zeilenumbrüchen in `ca_pem` hinterlegen (YAML-Editor: Blockwert mit `|`). „ca.pem“ nutzt die Hersteller-CA-Liste, „off“ unverschlüsseltes MQTT. Der Broker muss derselbe sein, den die HA-MQTT-Integration nutzt. Ein eigener Discovery-Präfix lässt sich einstellen. HA braucht Publish-Rechte für Discovery und Plug-Befehle, der Plug die passenden Rechte für seinen Topic-Zweig. Secrets nur in der lokalen App-Konfiguration ablegen.
3. Starten, Oberfläche öffnen und den ersten Plug in der Nähe des Pi einstecken. Neue Werks-SSIDs erscheinen in der App und als persistente Benachrichtigung in HA. Für eine Vorlage ein registriertes Gerät auswählen, IP ergänzen, falls sie fehlt, und „Gerätekonfiguration lesen“ wählen. Ein geschütztes Vorbild kann das konfigurierte Shelly-Admin-Passwort verwenden. Vorlagen brauchen eine in HA zuordenbare MAC und eine erreichbare RPC-API.
4. Namen, HA-Bereich und Geräteart auswählen. Die Etage wird aus HA abgeleitet oder im Formular ergänzt. Die App erzeugt live `shellies/Etage/Raum/Geraeteart/Name`, prüft bekannte Prefixe und erlaubt manuelles Bearbeiten. Ein abweichender MQTT-Raumname und eine ergänzte Etage werden bei der Einrichtung für den Bereich gespeichert. Die Verbindung stammt aus dem lokalen IoT-Profil. Das Gerätevorbild liefert kompatible Geräteeinstellungen.
5. Für netzbetriebene Geräte installiert der Assistent verfügbare stabile Firmwareupdates. Nach jedem gestarteten Update wartet er 30 Sekunden, bevor er den Plug erneut abfragt. Sobald die installierte Version bestätigt ist, sucht er nach dem nächsten stabilen Update. Er schreibt danach MQTT und die freigegebenen Geräteeinstellungen. Er wartet auf alle primären MQTT-Entitäten in HA und schließt bei Einrichtung über Werks-WLAN den Shelly-AP. Während des gesamten Tests erfolgt kein automatischer Ein-/Aus-Schaltbefehl.
6. Im Abschlussdialog das vorhandene Label „Weihnachten“ auswählen oder ein anderes vorhandenes Label zuweisen. Die Zielentität und eine gleichartige Referenz auswählen, um Verwendungen in Automationen und Skripten zu prüfen. Passende Schalter-, Licht- und Rolloaktionen lassen sich einzeln oder gesammelt erweitern. Bezüge für Rauch- und Batteriesensoren werden zur manuellen Prüfung angezeigt. Den Arbeitsstand vorher und nachher sichert er lokal. Die Rücknahme prüft, ob der gespeicherte Stand noch aktuell ist. Zeitgleiche Änderungen in weiteren HA-Editoren vermeiden.

Über „Weiteres Gerät im selben Raum“ den nächsten Shelly wählen. Raum, Etage, Geräteart und ein vorhandenes Vorbild werden vorbelegt. Der neue Gerätename erzeugt den neuen Prefix.

## Unterbrechungen und Grenzen

- Die Vorlage übernimmt kompatible Geräteeinstellungen für LED-Anzeige und Nachtmodus, Tasten, Schaltausgang, Gerätesuche, Standort, Zeitserver, Bluetooth, Cloud und Matter. Die App liest die übertragenen Werte am Ziel zurück und zeigt bestätigte, ausgelassene und fehlgeschlagene Felder. Elektrische Schutzgrenzen werden nur beim selben Gerätemodell übernommen. Gerätename und MQTT-Topic werden neu vergeben, Zugangsdaten und Zertifikat stammen aus dem lokalen App-Profil. Gerätegebundene IP-Einstellungen, Kopplungen, Skripte, Zeitpläne und Webhooks bleiben außerhalb der Übernahme.
- Nach einem Abbruch „Fortsetzen“ wählen. Falls der Plug schon dem Zielnetz beigetreten ist, seine DHCP-Adresse eingeben. Die App prüft die MAC vor dem Fortsetzen. War das WLAN-Passwort falsch, das lokale Profil korrigieren, neu starten und mit leerem IP-Feld wiederholen.
- Die MAC-Prüfung schützt vor versehentlicher Verwechslung. Werks-AP und lokale HTTP-RPC bieten beim erstmaligen Einrichten keine kryptografische Geräteauthentifizierung. Nur eigene, physisch zuordenbare Geräte in vertrauenswürdiger Funkumgebung provisionieren.
- Discovery verwendet den Originalgenerator des Gerätewechsel-Tools 0.3.20. Er erzeugt modellabhängig Schalter, Messwerte und Diagnoseentitäten. Modell und Gerätekonfiguration müssen vom mitgelieferten Gen2+-Generator unterstützt werden. Bei netzbetriebenen Geräten aktualisiert ein lokaler Statusabruf alle zwei Minuten die Diagnose. Die zugehörigen Lizenzen und Quellrevisionen stehen unter device_migrator/vendor. Keine Migration eines bereits registrierten Plugs. Ein als Vorlage verwendeter Plug bleibt separat steuerbar.
- Automationsbearbeitung betrifft über die HA-Editor-API erreichbare Einträge, explizite, kompatible Schalter-, Licht- und Rolloziele. Nicht lesbare Konfigurationen werden aufgelistet. Templates, Blueprints, Geräteauslöser, Packages und indirekte Gruppen-/Skriptaufrufe brauchen manuelle Prüfung. HA bietet für die verwendete Schreib-API keine atomare Versionsprüfung zwischen Vorschau und Speichern.
- Die App verwendet den Supervisor für WLAN und HA-Administrator-APIs für Geräte-, Entitäts- und Labelregistrierung sowie Änderungen in den HA-Editoren. Webzugriff läuft über Ingress. Lokale Vorgänge und Sicherungen liegen in /data. HA-Backups mit App-Daten vertraulich behandeln.
- Die App braucht keine UniFi-Anmeldung. Firmware-Download, DNS, Zeitabgleich und MQTT müssen im IoT-VLAN funktionieren. HA muss das Gerät auf TCP 80 erreichen können. Für die regelmäßige Diagnose empfiehlt sich eine DHCP-Reservierung im Zielnetz. Die HA-Brokerkennung braucht für den Diagnoseabgleich auch Publish-Rechte auf status/rpc, status/sys, online und die Status-Topics der Kanäle unter dem Geräte-Topic.

## Prüfung

Lokal mit Python 3.12, aiohttp und `python -m unittest discover -s tests -v` prüfen. Die Tests simulieren Supervisor, Shelly-RPC und HA. Für die Hardwareabnahme zunächst einen einzelnen Plug mit identifizierbarer MAC verwenden. Danach denselben Ablauf mit einem zweiten Plug derselben Vorlage durchführen und beide Schalter getrennt prüfen.

## Schnittstellen

[Supervisor-Netzwerk](https://contributors.home-assistant.io/apps/supervisor-api/host/) · [HA-App-Kommunikation](https://contributors.home-assistant.io/apps/guides/communication/) · [Shelly RPC](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Shelly/) · [Shelly MQTT](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Mqtt/) · [HA MQTT](https://www.home-assistant.io/integrations/mqtt/)
