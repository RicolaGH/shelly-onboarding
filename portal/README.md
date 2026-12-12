# SmartHomeMaster · Service-Zentrale 0.4.0

Eine Bedienoberfläche für den Betreiber, mehrere Kunden und mehrere Standorte je Kunde. Die Zentrale läuft unabhängig von Home Assistant. Sie nutzt den Hausplan 0.3.3 aus demselben Quellpaket. Für diese Version ist kein neues HA-Update notwendig.

## Windows-Schnellstart

1. Python 3.12 mit dem Windows-Launcher installieren. Prüfen mit `py -3.12 --version`.
2. Das vollständige Projektarchiv entpacken. Die Nachbarordner `portal` und `shelly_onboarding` zusammen lassen.
3. `portal/Start.cmd` doppelt anklicken. Beim ersten Start werden die Pakete in einer eigenen Python-Umgebung unter `%LOCALAPPDATA%\SmartHomeMaster\venv040` installiert.
4. Ein eigenes starkes Masterpasswort mit mindestens 16 Zeichen wählen, zweimal eingeben und im Passwortmanager sichern. Die Eingabe bleibt unsichtbar. Es gibt keine Rücksetzfunktion für das verschlüsselte Verzeichnis.
5. [Lokale Zentrale öffnen](http://127.0.0.1:8410/) und mit demselben Passwort anmelden. Das Startfenster geöffnet lassen. Zum Beenden abmelden und im Startfenster Strg+C drücken.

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
