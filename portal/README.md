# SmartHomeMaster · Service-Zentrale 0.8.0

Die Betreiber-Zentrale verwaltet mehrere Kunden mit jeweils eigenen Standorten. Sie nutzt den Hausplan 0.8.0 und läuft unabhängig von Home Assistant. Für die Freigabe mobiler Plugs oder Displays prüft die Zentrale die vom Standort gemeldeten Planformate.

**Rechnerwechsel:** Vor dem ersten Start die Anleitung zur Wiederherstellung unten beachten.

## Windows-Schnellstart

1. Python 3.12 mit dem Windows-Launcher installieren. Prüfen mit `py -3.12 --version`.
2. Das vollständige Projektarchiv entpacken. Die Nachbarordner `portal` und `shelly_onboarding` zusammen lassen.
3. `portal/Start.cmd` doppelt anklicken. Beim ersten Start werden die Pakete in einer eigenen Python-Umgebung unter `%LOCALAPPDATA%\SmartHomeMaster\venv040` installiert.
4. Die [lokale Zentrale](http://127.0.0.1:8410/) öffnet sich im Browser. Das bisherige Masterpasswort einmal dort eingeben. Nur bei einer echten Ersteinrichtung **Neu einrichten** wählen, ein starkes Passwort mit mindestens 16 Zeichen festlegen, bestätigen und im Passwortmanager sichern. Eine Passwortzurücksetzung ist nicht möglich.
5. Das Startfenster geöffnet lassen. Ein erneuter Start derselben lokalen Version öffnet die laufende Zentrale. Zum Beenden abmelden und im Startfenster Strg+C drücken.

## Geräte simulieren

Im Hausplan **Geräte simulieren** für Beispiele oder am geplanten Gerät **… → Soll-Ist-Vergleich** wählen. [Testfälle und Grenzen](../HAUSPLAN.md#soll-ist-vergleich).

## Technische Vorgaben ab 0.7.1

**Gerätestandards** öffnet die Modellauswahl für Shelly 2PM Gen4 im Rollladenprofil, Pro Dimmer 1PM, Pro Dimmer 2PM und Plus Smoke. Jedes Modell hat einen eigenen Versionsstand. Über **Technische Vorgaben** an der Kundenkarte lassen sich einzelne Felder für diesen Kunden überschreiben. Beide Ebenen liegen im verschlüsselten Verzeichnis und werden mit dessen Sicherung abgeglichen. Die Versionsnummer zählt die Änderungen je Ebene. Bereits freigegebene Projekte behalten ihre Kopie. Bei abweichenden Versionsständen erscheint am Standort der Hinweis **Vorgaben prüfen**. Im Hausplan unter **Gerätevorgaben** die Änderungen vergleichen, in den Entwurf übernehmen und nach Prüfung je Haus freigeben. [Anleitung und Grenzen](../HAUSPLAN.md#gerätevorgaben).

## Gerätesicherheit ab 0.7.2

Unter **Kunden & Standorte → Gerätesicherheit** ein Gerätepasswort erzeugen oder eingeben. Jede Anzeige, Änderung und Übergabe erfordert das Masterpasswort. Für die HA-App ausschließlich die Funktion **Für HA verschlüsseln** verwenden. [Kopplung, Wiederherstellung und Wechsel](../HAUSPLAN.md#gerätesicherheit).

## Update von 0.5.1 bis 0.7.2

Offene Entwürfe prüfen, gewünschte Änderungen freigeben und die verschlüsselte Verzeichnissicherung speichern. Die bisherige Zentrale mit Strg+C beenden. Das vollständige Archiv in einen frischen Ordner entpacken und unter demselben Windows-Benutzer `portal/Start.cmd` starten. Die HA-App ebenfalls auf 0.8.0 aktualisieren und **GitHub abgleichen** wählen. Details zur [Planung mobiler Plugs und Displays](../HAUSPLAN.md#mobile-plugs-und-displays).

Falls unerwartet die Ersteinrichtung erscheint, **keine neue Datenbank anlegen**. Den im Startfenster angezeigten Pfad, Windows-Benutzer und ggf. `SHM_DATA` prüfen. Bei einem Rechnerwechsel die Wiederherstellung unten verwenden. Sie läuft weiterhin separat über `Wiederherstellen.cmd`.

Die Zentrale öffnet das Kundenverzeichnis erst nach erfolgreicher Anmeldung. Nach Abmeldung oder Ablauf der letzten Sitzung schließt sie die Datenbank, sobald laufende Anfragen abgeschlossen sind.

## Update von 0.5.0

Offene Serienvorschauen vor dem Schließen sichern oder die gewünschten Mengen notieren. Nur freigegebene Hauspläne sind auf GitHub gespeichert. Einen übernommenen, noch offenen Entwurf bei Bedarf vor dem Schließen freigeben. Die laufende Zentrale mit Strg+C beenden und die neue Version über `portal/Start.cmd` aus dem entpackten Archiv öffnen. Die bisherige Datenbank weiterverwenden. Vorhandene Geräte bleiben unverändert. Zum gezielten Wechsel siehe [Namen und MQTT](../HAUSPLAN.md).

## Umstieg von 0.4.2 und eigene Vorlagen

1. Offene Entwürfe prüfen und gewünschte Änderungen freigeben. Im Kundenverzeichnis **Jetzt abgleichen** und eine verschlüsselte Sicherung speichern.
2. Das bisherige Startfenster mit Strg+C beenden, damit Port 8410 frei wird. Das vollständige Archiv in einen frischen Ordner entpacken und dort `portal/Start.cmd` starten. Datenverzeichnis und Passwort beibehalten. Bei einem normalen Update ist keine Wiederherstellung nötig.
3. Den vorhandenen Standort öffnen und die [Planungsansichten und Serienanlage](../HAUSPLAN.md) nutzen. **Als Vorlage speichern** im Geräteeditor speichert Modell, Geräteart, Betriebsart und passende technische Optionen direkt im verschlüsselten Kundenverzeichnis. Der Vorlagenname ist kundenübergreifend sichtbar und sollte keine Kundendaten enthalten. Räume, Kanalnamen, Gerätenamen, Netzwerkdaten und MQTT-Prefixe werden aus dem Gerät nicht in die Vorlage kopiert.
4. Über **Vorlage nutzen** ein Gerät vorbereiten oder mit **Serie planen** mehrere Räume wählen. Die Zentrale gleicht Vorlagen über die bestehende Verzeichnissynchronisation ab, sofern eingerichtet. Eine Vorlagenänderung oder -löschung ändert keine bereits geplanten Geräte. Hauspläne bleiben getrennt. Nur **Hausplan freigeben** veröffentlicht einen Plan.

## Update von 0.4.1

Bei „Abgleich offen“ zuerst **Verschlüsselte Sicherung speichern**. Die alte Zentrale mit Strg+C beenden und das neue Archiv separat entpacken. Auf demselben Rechner **portal/Start.cmd** mit demselben Benutzer und Masterpasswort starten. Die vorhandene Datenbank und die bisherige Verbindung werden weiterverwendet. Bei abweichender Dateigröße versucht die Zentrale, die gleiche Git-Version erneut über die Blob-API abzurufen. Ohne gültige Prüfsumme stoppt der Abgleich. Bei wiederholten Fehlern die vollständige Statusmeldung prüfen und beide Datenstände behalten.

## Update von 0.4.0 und GitHub-Sicherung

Die Zentrale behält das lokale Arbeitsverzeichnis. Eine Kopie des verschlüsselten Kundenverzeichnisses kann über ein eigenes privates Repository abgeglichen werden. Die HA-App und die Haus-Repositories bleiben unverändert.

1. Bei einem Update die laufende Zentrale mit Strg+C beenden und die bisherige `kunden.db` separat sichern. Das neue Archiv in einen frischen Ordner entpacken. Auf demselben Rechner `portal/Start.cmd` mit dem bisherigen Masterpasswort starten. Die vorhandenen Daten aus `%USERPROFILE%\.smarthomemaster` bzw. `SHM_DATA` werden weiterverwendet. Bei unerwarteter Ersteinrichtung abbrechen und den Pfad prüfen.
2. **Verschlüsselte Sicherung speichern** anklicken. Die heruntergeladene Datei separat aufbewahren. Sie enthält Kunden, Standorte, gespeicherte Shelly-Passwörter einschließlich des letzten Vorgängers und Zugangstokens zu den Haus-Repositories. Für jede Sicherung ist das bisherige Masterpasswort erforderlich.
3. [Privates Repository anlegen](https://github.com/new), beispielsweise `SmartHomeMaster-Zentrale`, mit README und Branch `main`. Zugriff nur für den Betreiber. Kein Haus- oder Code-Repository dafür verwenden.
4. [Fine-grained Token erstellen](https://github.com/settings/personal-access-tokens/new). Ausschließlich das zentrale Repository auswählen und **Contents → Read and write** vergeben. Keine Tokens in Git-Dateien oder Chatnachrichten eintragen.
5. In der Zentrale **GitHub verbinden** wählen, `Eigentümer/SmartHomeMaster-Zentrale`, Branch und Token eingeben. **Verbinden und abgleichen** legt `registry.enc` an. Prüfen, ob **Abgeglichen** und ein aktueller Zeitpunkt angezeigt werden. Das Repository dauerhaft privat halten.
6. Bei jeder Anmeldung und beim Speichern von Kunden oder Standorten erfolgt ein Abgleich. **Jetzt abgleichen** vor dem Wechsel zwischen Rechnern oder nach einem Verbindungsfehler verwenden. **Liste neu laden** aktualisiert nur die Übersicht und die Hausstände. Die Oberfläche zeigt den letzten erfolgreichen Abgleich an. Es gibt keinen permanenten Hintergrunddienst.

Der zentrale Token liegt nur in der lokalen verschlüsselten Datenbank. Bei Ablauf über **Token ersetzen** aktualisieren. Die verschlüsselten Exporte enthalten den Salt und den authentifizierten Verzeichnisdatensatz. Masterpasswort und zentraler Zugriffstoken werden nicht exportiert. Die Hauspläne und Gerätebestände liegen separat in ihren jeweiligen Repositories. Eine unabhängige Kopie der Sicherung und Zugang zum Passwortmanager auch bei Laptopverlust vorsehen. GitHub behält die Versionshistorie einschließlich früherer verschlüsselter Zugangsdaten. Nicht mehr benötigte Tokens widerrufen.

### Wiederherstellen auf einem neuen Rechner

1. Python und das vollständige Programm bereitstellen. Vor dem ersten Start **portal/Wiederherstellen.cmd** ausführen. Unter Linux im Projektordner `python portal/service.py --restore` mit den installierten Abhängigkeiten verwenden.
2. **G** lädt aus GitHub. Repository, Branch, eigenen gültigen zentralen Token und bisheriges Masterpasswort eingeben. **D** liest eine heruntergeladene Sicherungsdatei anhand ihres Pfads und des bisherigen Masterpassworts. Eine Dateiwiederherstellung startet zunächst lokal. Für eine bestehende aktuellere GitHub-Sicherung G bevorzugen.
3. Nach erfolgreicher Prüfung **Start.cmd** starten und anmelden. Bei G bleibt der Abgleich eingerichtet. Bei D kann eine identische GitHub-Datei oder ein neues privates Repository verbunden werden.
4. Existiert schon eine `kunden.db`, wird die Wiederherstellung abgebrochen. Für einen Test ein leeres Verzeichnis über `SHM_DATA` angeben. Die vorhandene Datenbank nicht löschen.

### Fehlerfälle

- **Abgleich offen** bedeutet, dass die lokale Änderung noch keine Bestätigung von GitHub hat. Verbindung und Token prüfen, dann **Jetzt abgleichen**. Das Anlegen oder Prüfen eines Standorts benötigt Zugriff auf das jeweilige Haus-Repository.
- **Konflikt** bedeutet, dass sich beide Stände seit der letzten Synchronisation geändert haben. Die Anwendung überschreibt keinen davon. Zuerst eine verschlüsselte lokale Sicherung herunterladen. Die lokale Änderung dokumentieren und den GitHub-Stand in einem separaten, leeren Datenverzeichnis wiederherstellen. Abweichungen prüfen und gewünschte Änderungen dort manuell übernehmen. Anschließend nur den abgeglichenen Stand weiterverwenden. Vor dem Wechsel zwischen Datenverzeichnissen den Dienst beenden.
- Eine fremde, beschädigte oder unerwartet fehlende Sicherung stoppt den Abgleich. Ein bestehender GitHub-Stand wird beim ersten Verbinden nur akzeptiert, wenn er exakt mit dem lokalen Export übereinstimmt. Die maximale GitHub-Exportgröße beträgt 1.000.000 Bytes. Manuelle Sicherungen bleiben unabhängig davon möglich.

## Ersten Standort anbinden

1. **Kunde anlegen**, eine eindeutige Nummer und einen Namen eingeben. Ansprechpartner ist optional.
2. **+ Standort** anklicken. Der Anzeigename gilt nur in der Zentrale. Für ein bestehendes Haus die Werte von `house_repo` und `house_branch` aus der HA-App unverändert übernehmen. Das öffentliche Programm-Repository enthält keine Kundendaten.
3. Für die Zentrale einen eigenen GitHub Fine-grained Personal Access Token für genau das private Standort-Repository mit **Contents → Read and write** erstellen. Nur lokal in das Tokenfeld eingeben. Bei einem neuen Haus zuerst ein privates Repository mit README und Branch anlegen. Der Branch muss direkte Commits erlauben.
4. **Prüfen und speichern** liest die Repository-Identität, Branch, Freigabe und den gemeldeten Bestand. Es findet keine Testfreigabe statt. Schreibrechte können daher erst beim Freigeben abschließend bestätigt werden.
5. **Hausplan öffnen**. Vor der ersten Änderung die achtstellige Kennung des freigegebenen Stands mit der Anzeige in HA vergleichen. Bei unerwartet leerem Plan nicht freigeben. Repository und Branch kontrollieren.
6. Erst **Hausplan freigeben** veröffentlicht den Plan. Bei Konflikten Änderungen vor dem Neuladen separat notieren. Es gibt keine automatische Zusammenführung. In HA **GitHub abgleichen** wählen oder den nächsten Abgleich abwarten. Die Freigabe führt keine Gerätebefehle aus.

**Verbindung** ändert Anzeigename oder Token. Ein leeres Tokenfeld behält den bisherigen Zugang. Repository, Branch und Kunde bleiben fest zugeordnet. Ein Repository kann nur einmal verknüpft werden, auch unter einem anderen Branch. Jede HA-Installation bleibt für den Bestand ihres Standorts zuständig.

## Alltag und Sicherung

- Die Übersicht zählt fertig gemeldete Planpositionen. „Eingerichtet“ ist keine physische Abnahme. Beim Öffnen der Übersicht werden Zusammenfassungen bis zu fünf Minuten wiederverwendet. **Liste neu laden** ruft sie erneut ab. Das Öffnen eines Hauses liest den aktuellen Plan.
- Die Zentrale speichert Entwürfe im Sitzungsspeicher des Tabs. Vor dem Schließen freigeben. Nach 30 Minuten ohne API-Zugriff in einem zweiten Tab erneut anmelden. Vor der Abmeldung alle offenen Hauspläne schließen. Ein geöffnetes Dokument kann weiterhin sichtbar sein.
- Kundenstammdaten, Zuordnungen und Tokens liegen in einem verschlüsselten Datensatz in `%USERPROFILE%\.smarthomemaster\kunden.db` (scrypt und Fernet). Die Zentrale vor einer Sicherung beenden und diese Datei getrennt vom Masterpasswort sichern. Zur Wiederherstellung vor dem Start an denselben Ort kopieren. Der GitHub-Hausplan enthält keine Sicherung des Kundenverzeichnisses. Die gespeicherten Freigaben bleiben bei Verlust der lokalen Datei im jeweiligen Repository.
- Bei Tokenwechsel zuerst in der Zentrale die neue Verbindung prüfen, danach den abgelösten Token widerrufen. Den separaten Zugang der HA-App beibehalten.
- Für einen Test mit echten Kundendaten zuerst Zugriffsschutz, Aufbewahrung, Löschprozesse und die gewählte Datenablage betrieblich klären. Die Version hat noch keine Lösch- oder Übergabeoberfläche. Zunächst mit dem eigenen Standort testen.

## Betrieb und spätere Portalrollen

Python 3.12, eigenes venv, `python -m pip install -r portal/requirements.txt`, danach `python portal/service.py`. Mit `SHM_DATA` lässt sich ein anderes privates Datenverzeichnis festlegen. Pro Datenverzeichnis eine Instanz betreiben.

Standardmäßig bindet der Prozess ausschließlich an 127.0.0.1 auf Port 8410. Für einen späteren Serverbetrieb kann `SHM_ORIGIN` auf die externe HTTPS-Origin ohne Pfad und ohne abschließenden Schrägstrich gesetzt werden. Der Prozess bleibt lokal gebunden. Ein separater Reverse-Proxy muss den originalen Host samt etwaigem Port beibehalten. Ein öffentlicher Betrieb ist nicht Teil dieser Auslieferung. Vor externer Freischaltung eigenen Zugangsschutz mit MFA, Schlüsselverwaltung, Backup und Sicherheitsprüfung einplanen.

Die Version nutzt eine Betreiberidentität. Stabile Kunden- und Standort-IDs, standortgebundene URLs, zentrale serverseitige Berechtigungsprüfung und die feste GitHub-ID schaffen die Grundlage für spätere Portalrechte. Es existiert keine Anmeldung für Kunden. Für das Kundenportal sind getrennte Benutzerkonten, Zuordnungen je Standort, eingeschränkte Datenansichten, Freigabeabläufe und ein Änderungsprotokoll erforderlich. Die Betreiberübersicht und die Verwaltung der Tokens bleiben betreiberintern.

## Tests

Aus dem Projektverzeichnis mit installierten Abhängigkeiten ausführen.

```sh
python -m unittest discover -s portal
python -m unittest discover -s tests
```

Die Portaltests arbeiten mit einem temporären Verzeichnis und simulierten privaten Repositories.
