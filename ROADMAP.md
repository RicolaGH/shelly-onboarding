# SmartHomeMaster · Entwicklungsplan nach 0.5.1

**Stand 13. Dezember 2026** · Verabschiedeter Plan für Betreiber-Zentrale, Hausplan und Home-Assistant-App.

- [x] 0.5.2 · Betreiber-Zentrale mit einer Anmeldung im Browser. Automatische Tests und Datenübernahme aus 0.5.1 bestanden. Vom Betreiber bestätigt.
- [x] 0.6.0 · Planformat 2, Kompatibilitätsprüfung, mobile Plugs und [Displayplanung](HAUSPLAN.md#mobile-plugs-und-displays). Planung und Abgleich bestätigt.
- [ ] Hardwaretest aus 0.6.1 · Umzug und Geräteerkennung bei verfügbarem Standortzugriff nachholen.
- [x] 0.7.0 · [Rollo-Vorgaben](HAUSPLAN.md#rollo-vorgaben) mit drei Ebenen und Auswirkungsanalyse. Vererbung und Rückkehr zum Kundenwert im Hausplan bestätigt.
- [x] 0.7.1 · [Gerätevorgaben](HAUSPLAN.md#gerätevorgaben) auf Pro Dimmer 1PM, Pro Dimmer 2PM und Plus Smoke erweitern. Praxistest der neuen Modelle offen.
- [x] 0.7.2 · [Standortpasswort und Kopplung](HAUSPLAN.md#gerätesicherheit), lokaler Zugriff und Wiederherstellung. Hardwareabnahme je Modell und Firmware offen.
- [ ] 0.7.3 · Versionierter Gerätekatalog für die vier Modellprofile.
- [ ] 0.7.4 · Änderungen der Gerätefähigkeiten nach Firmwarewechsel erkennen.
- [ ] 0.7.5 · Fähigkeiten und Firmware prüfen, Soll-Ist-Vergleich, Sicherung, gezielte Anwendung und Rücklesen je Gerät. Modellweise mit Hardware abnehmen.
- [ ] 0.8.0 · Geprüfte Displayprofile freigeben.

## Reihenfolge und Abnahme

| Version | Lieferumfang | Voraussetzung und Abnahme |
|---|---|---|
| 0.5.2 | Einmal entsperren im Browser | Laptop. Ein regulärer Start erfordert eine Passworteingabe. Ohne Anmeldung sind weder Kundendaten noch GitHub-Abgleich verfügbar. |
| 0.6.0 | Ortsbezug, stabile Kennungen, Displayplanung, kompatibles Planformat | Vor der nächsten Serienanlage. Testplan mit elf Rollläden laden. Ein unveränderter Altplan behält sämtliche Prefixe und Freigabezustände. |
| 0.6.1 | Plug umziehen und Hardwarebestand auslesen | Mit einem Plug testen. Drei Beispieldisplays anhand tatsächlicher Modellkennung und Firmware identifizieren. Erst lesend. |
| 0.7.0 | Technische Standards pro Feld und Auswirkungsanalyse | Ohne Hardware planbar. Ein Standard für 2PM Gen4 im Rollladenprofil und eine Geräteausnahme dienen als Pilot. |
| 0.7.1 | Vier Modellprofile im Plan | Getrennte Kanäle, Modellversionen und Hausfreigaben prüfen. |
| 0.7.2 | Standortpasswort und Geräteanmeldung | Standorttrennung, Anzeigen nach erneuter Anmeldung, Neustart, Wiederherstellung und unterbrochenen Passwortwechsel prüfen. |
| 0.7.3 | Versionierter Katalog | Geprüfte Definitionen für vier Gerätetypen, bestehende Planstände erhalten. |
| 0.7.4 | Firmwarevergleich | Neue, entfallene und geänderte Felder melden, ungeprüfte Schreibzugriffe sperren. |
| 0.7.5 | Vorgaben je Modell anwenden und zurücklesen, beim Rollo nach Kalibrierung kontrollieren | Vor-Ort-Termin mit einem repräsentativen Antrieb. Erst nach bestandener Abnahme weitere gleichartige Geräte freigeben. |
| 0.8.0 | Displayeinrichtung und weitere Modellprofile | Je Modell und Firmware nur tatsächlich geprüfte Funktionen freischalten. Manuelle Schritte bleiben im Abnahmeprotokoll sichtbar. |

0.7.0 wurde vorgezogen. Der Umfang aus 0.6.1 wird in eine spätere Version eingeplant. Die Hardwaretermine bestimmen, wann Schreiben und Abnahme möglich sind. Produktive Geräte bleiben bis zu einem expliziten Einrichtungsauftrag unverändert.

## 1 · Mobile Geräte

**Hausplan → Gerät → Einsatzart.** Optionen „Ortsfest“ und „Mobil“. Neue Plugs schlagen „Mobil“ vor. Eine dauerhaft eingesetzte Steckdose kann ortsfest bleiben. Bestehende Geräte behalten immer ihren bisherigen Prefix. Die Klassifikation ist unabhängig vom Hersteller.

| Eigenschaft | Jahr 1 | Jahr 2 | Späterer anderer Einsatz |
|---|---|---|---|
| Technische Planposition | P001 | P001 | P001 |
| MQTT-Prefix | `shellies/Mobil/Plug/P001` | gleich | gleich |
| Anzeigename | Weihnachtsstern | Weihnachtsstern | Leselampe |
| Einsatzraum | Raum A | Raum B | Schlafzimmer |
| HA-Label | Weihnachtsbeleuchtung | Weihnachtsbeleuchtung | entfernen |
| Hardwarebindung | MAC des ersten Plugs | gleich | gleich, sofern Gerät unverändert |

Der Standort besitzt eine interne, unveränderliche Plan-ID und eine lesbare Kennung. P001 wird je Standort reserviert, im Plan gespeichert, auf dem Gerät beschriftet und bei Löschung nicht neu vergeben. Die MAC dient der Hardwarebindung. Der Anzeigename und die saisonale Funktion können wechseln. Bei einem gemeinsamen Broker für mehrere Häuser kommt eine eindeutige Standortkennung in den Pfad. Das gilt auch für ortsfeste Geräte. Keine Kundennamen in den technischen Pfad aufnehmen.

**Umzug innerhalb des Hauses.** Raum auswählen, bisherige und neue HA-Zuordnungen sowie betroffene Labels anzeigen, freigeben, über die HA-App gezielt anwenden und zurücklesen. Auch explizite Bereichszuordnungen einzelner Entitäten prüfen. Nur die freigegebenen Metadaten ändern. Keine erneute WLAN-Einrichtung, keine erneute MQTT-Anmeldung und kein Schaltbefehl für einen reinen Raumwechsel. Bei fehlender HA-Bereichs-ID bleibt die Zuordnung offen. Bei saisonaler Einlagerung den Raum leeren, die Kennung reservieren und Erreichbarkeitsmeldungen entsprechend kennzeichnen.

**Grenzfälle.** Ein Geräteersatz, ein Wechsel zwischen Kunden und eine Änderung des technischen Prefixes sind eigene Vorgänge. Ein gleichbleibender Prefix allein garantiert beim Hardwaretausch keine gleichbleibenden HA-Entitäten. Bei bestehenden Plugs mit Raum im Prefix erst Abhängigkeiten prüfen, dann separat migrieren. Nach einem Umzug raumbasierte Automationen und Labels kontrollieren. Bei einer geänderten Funktion alte saisonale Labels nicht blind weiterführen.

**Betroffene Stellen.** Modellkatalog und Hausplan für Einsatzart und Kennung, Planberechnung für Eindeutigkeit, Serienanlage für Vorschläge, HA-App für den gezielten Metadatenabgleich. Die aktuelle Planaktualisierung in `app.py` beginnt wieder in der MQTT-Phase und eignet sich daher nicht unverändert für Umzüge.

## 2 · Einmalige Anmeldung

**Betreiber-Zentrale → lokaler Start.** Das Konsolenfenster startet nur den lokalen Dienst auf 127.0.0.1. Erst das Browserformular öffnet mit dem Masterpasswort die bisherige verschlüsselte Datenbank. Dieselbe erfolgreiche Prüfung erstellt die Sitzung und startet den Abgleich. Bei nicht erreichbarem GitHub die lokale Anmeldung mit sichtbarem Hinweis zulassen.

- In `portal/service.py` das Öffnen des Verzeichnisses und die Initialisierung von Sync vom Prozessstart in die erfolgreiche Anmeldung verlegen. In `portal/registry_store.py` Öffnen und explizite Ersteinrichtung trennen.
- Bei Ersteinrichtung neues Passwort einmal bestätigen. Bei fehlender Datei zuerst die Auswahl „Wiederherstellen“ oder „Neu einrichten“ zeigen. Keine automatische leere Datenbank erzeugen.
- Masterpasswort weder als Datei, Kommandozeilenargument, URL-Parameter noch im Browser-Speicher hinterlegen. Bestehende Anmeldebegrenzung, Origin-Prüfung und Sitzungsablauf beibehalten. Bei Abmeldung oder Ablauf der letzten Sitzung offene Datenbankverbindung schließen und Schlüsselreferenzen freigeben. Laufende Schreibvorgänge geordnet beenden.
- Fehlerfälle testen: falsches Passwort, zweiter Tab, abgelaufene Sitzung, offline, belegter Port 8410 und Neustart nach Update. Für das spätere Kundenportal bleiben persönliche Benutzerkonten von diesem lokalen Entsperrverfahren getrennt.

## 3 · Drei Beispieldisplays

Drei Geräte im Testplan als D01, D02, D03 planen. Modell, Montageort und Dashboard erst nach Bestätigung zuordnen. X1i, X2i und XL als erste Katalogkandidaten berücksichtigen. Ursprüngliches Wall Display und X2 getrennt identifizieren. Die Stückliste zählt physische Geräte, keine Modellvarianten oder einzelnen Sensoren.

| Ebene | Geplante Informationen |
|---|---|
| Hausplan | Display-ID, Modell oder „noch offen“, Montageort, Dashboard-Referenz, Zielräume, Ausrichtung, gewünschte Funktionen |
| Lokaler Bestand | Modellkennung, Firmware, MAC, erkannte Komponenten, unterstützte Lese- und Schreibmethoden |
| Abnahme | Erreichbar, HA-Verbindung, Dashboard sichtbar, Bedienung und Anzeigemodus vor Ort geprüft |

Ein Display ist eine eigene Geräteklasse mit optionalen Relais, Sensoren und Bedienfunktionen. Der Plan kann pro Funktion „automatisch“, „manuell“ oder „nicht unterstützt“ ausweisen. Die Kategorie „Bedienung“ ergänzen. HA-Dashboard, native Shelly-Integration und MQTT getrennt betrachten. Ohne bestätigten MQTT-Bedarf kein erzwungener Prefix. Keine HA-Passwörter oder Zugriffstokens im Hausplan. Bei offenen Modellen keine automatische Bestellung und keine reguläre Aktor-Einrichtung anbieten.

## 4 · Technische Einstellungen nach Gerätetyp

### Wo werden Werte gepflegt?

| Oberfläche | Aufgabe | Ablage |
|---|---|---|
| Zentrale → Gerätestandards | Versionierte Basiseinstellungen pro Hersteller, Modell, Generation und Betriebsart | Verschlüsseltes Betreiberverzeichnis |
| Kunde → Technische Vorgaben | Nur abweichende Felder pro Gerätetyp für alle Häuser dieses Kunden | Verschlüsseltes Betreiberverzeichnis |
| Hausplan → Gerät → Erweitert | Einzelne Ausnahmen, angezeigte Quelle und Rückkehr zur Vererbung | Privater Hausplan |
| Freigabe → Änderungen prüfen | Aufgelöste Werte, Profilversion und Ausnahmen je Gerät festschreiben | Je Standort eigene freigegebene Planversion |
| HA-App → Prüfen und anwenden | Fähigkeiten feststellen, Unterschiede anzeigen, schreiben, zurücklesen, Ergebnis melden | Lokaler Auftrag und bereinigter Standortbestand |

**Vererbung pro Feld.** Geräteausnahme vor Kundenwert vor freigegebenem Typstandard. Fehlt auf allen Ebenen eine Vorgabe, den Gerätewert unverändert lassen. „Erben“, „Gerätewert behalten“ und ein expliziter Wert einschließlich „Aus“ oder 0 sind verschiedene Zustände. Ein gezielter Werksreset ist eine separate Aktion. Die bisherigen Vorlagen bleiben Kopierhilfen für die Anlage. Standards bleiben nachvollziehbar verknüpft.

**Änderung eines Standards.** Neue Projekte übernehmen die aktuelle freigegebene Standardversion. Für Bestandsprojekte eine Liste betroffener Geräte berechnen. Änderungen kundenspezifisch bestätigen, pro Haus freigeben und erst dann lokal anwenden. Ein lokaler HA-Planer nutzt die freigegebene Kopie und benötigt keinen Zugang zur zentralen Kundendatenbank. Ein anderer Kunde und Geräte mit expliziter Ausnahme bleiben unberührt. Keine stillen Änderungen aufgrund einer neuen Standardversion.

### Pilot Shelly 2PM Gen4, Betriebsart Rollo

| Funktion | Technisches Feld | Behandlung |
|---|---|---|
| Maximale Öffnungs- und Schließzeit | `maxtime_open`, `maxtime_close` | Sekunden getrennt je Richtung prüfen |
| Maximale elektrische Leistung | `power_limit` | Watt, antriebsspezifisch und nur innerhalb bestätigter Gerätewerte |
| Hinderniserkennung | `obstruction_detection.enable`, `direction` | Aktivierung und überwachte Fahrtrichtung separat |
| Reaktion | `obstruction_detection.action` | Stoppen oder Richtungswechsel, nur bei unterstützter Kombination |
| Erkennungsschwelle und Anlaufzeit | `obstruction_detection.power_thr`, `holdoff` | Watt und Sekunden, nach Kalibrierung erneut prüfen |

Die maximale Fahrtzeit ist der passende Parameter im Rollladenprofil. Ein Auto-Off-Timer eines Schaltkanals ist eine andere Funktion. Leistungsgrenze und Schwelle der Hinderniserkennung haben ebenfalls unterschiedliche Aufgaben. Kein universeller Wattwert für alle Motoren. Für motorabhängige Werte zunächst „individuelle Prüfung erforderlich“ vorsehen. Zusätzlich zum Gerätetyp können später geprüfte Antriebsprofile angeboten werden.

### Wie wird aus Planung eine nachweisbare Einrichtung?

1. Zentrale definiert pro Feld Datentyp, Einheit, zulässige Werte, Abhängigkeiten, benötigtes Profil, bestätigte Firmwarestände und Prüfverfahren. Werte außerhalb des bekannten Umfangs bleiben als ungeprüft gekennzeichnet.
2. HA-App erkennt Modell, Hardwarekennung, Firmware, Betriebsart und aktuelle Komponenten. Nach Firmware- oder Profilwechsel erneut auslesen. Das Vorhandensein einer Lesemethode beweist keine Schreibbarkeit.
3. Nur bestätigte Felder zulassen. Fehlende Pflichtfunktionen blockieren die vollständige Abnahme. Optionale Abweichungen sichtbar protokollieren. Bei unbekannter Firmware zunächst lesend vergleichen.
4. Vorherigen Stand lokal sichern, Unterschiede und betroffene Geräte anzeigen, Auftrag an eine Planrevision binden. Nur gezielt ausgewählte Felder anwenden. Ein alter Kopierauftrag darf verbindliche Vorgaben nicht überschreiben.
5. Erforderlichen Neustart abwarten. Je Feld aus dem Gerät zurücklesen und Einheiten sowie zulässige Rundungen berücksichtigen. Bei unklarer Antwort erst lesen, bevor ein Auftrag wiederholt wird. Teilfehler nicht als Erfolg markieren.
6. Kalibrierung separat vor Ort durchführen. Shelly kann dabei den Wert für `power_thr` neu bestimmen. Während der Kalibrierung greift die Hinderniserkennung laut Hersteller nicht. Danach nochmals auslesen und Abweichungen fachlich bewerten. Keine automatische Rücksetzung eines Kalibrierwerts und keine unbeaufsichtigten Testfahrten.
7. Soll, Ist, Quelle, Firmware, Zeit und Ergebnis dokumentieren. „Konfiguration bestätigt“ und „Funktion vor Ort abgenommen“ getrennt anzeigen. Nach Änderungen relevanter Parameter oder Firmware die betroffenen Prüfungen neu öffnen.

### Testfall für die Vererbung

Mit elf geplanten 2PM arbeiten. Zuerst eine Ausnahme für einen Antrieb hinterlegen. Einen Kundenwert für dasselbe Feld ändern. Bei zehn erbenden Geräten muss die Vorschau den neuen Wert zeigen, beim elften den bisherigen Einzelwert. Anschließend die Ausnahme zurücknehmen und elf übereinstimmende Werte prüfen. Keine echte Fahrt aus diesem Softwaretest auslösen. Vor einer Serienübernahme einen Antrieb vor Ort mit dokumentierter Geräte- und Firmwarekennung prüfen.

## 5 · Gerätepasswort je Standort (0.7.2)

**Entscheidung.** Alle kompatiblen Shellys eines Standorts teilen ein eigenes Passwort. Mehrere Häuser desselben Kunden erhalten getrennte Zugangsdaten. Das Formular zeigt nur das Passwortfeld. Bei der [Shelly-RPC-Authentifizierung](https://shelly-api-docs.shelly.cloud/gen2/General/Authentication/) verwendet der Adapter intern den fest vorgegebenen Benutzer `admin`. WLAN, MQTT und das Masterpasswort der Zentrale bleiben getrennt.

**Bedienweg.** Zentrale → Kunde → Standort → Gerätesicherheit. Passwort erzeugen oder eingeben, standardmäßig verbergen, nach erneuter Masterpasswortprüfung kurz anzeigen. Verschlüsselte Speicherung mit Standortbindung und unabhängig von HA wiederherstellbarer Sicherung. Die HA-App erhält nur das Geheimnis ihres eigenen Standorts über einen geschützten Übergabeweg. Keine Zugangsdaten oder abgeleiteten Anmeldewerte in Hausplan, Gerätebestand, URLs oder Protokollen. Übergabe und Wiederherstellung vor dem ersten Schreibzugriff testen.

**Inbetriebnahme.** Identität, Modell, Firmware und vorhandenen Schutz vorab prüfen. Nach Firmware-, Netzwerk-, MQTT- und Geräteeinrichtung das gesicherte Passwort setzen und mit einer neuen Sitzung eine geschützte Leseoperation prüfen. Erst dann als bestätigt markieren. Bei bereits aktivem Schutz zuerst anmelden. Abweichende Bestandszugänge nur nach ausdrücklicher Freigabe umstellen. Auch spätere Diagnose, Updates und Wiederaufnahme müssen die Anmeldung unterstützen.

**Ausnahmen.** Schutzstatus und Unterstützung getrennt ausweisen. Fehlende Antwort, schlafendes Gerät oder ungeprüfte Firmware bleiben offen. Nur nachgewiesen inkompatible Modelle als nicht unterstützt markieren. Bei Verbindungsabbruch zuerst den Zustand prüfen. Bei Rotation bisheriges und neues Geheimnis verschlüsselt vorhalten, Fortschritt je Gerät dokumentieren und offene Geräte nachholen. Ein offengelegtes Standortpasswort erfordert den Wechsel an allen betroffenen Geräten.

**Abnahme.** 2PM Gen4, Pro Dimmer 1PM, Pro Dimmer 2PM und Plus Smoke je Modell und Firmware prüfen. Das bisherige Feld `shelly_admin_password` für Vorlagen löst keine automatische Passwortänderung aus.

## Technische Leitplanken für alle Versionen

- Version 0.5.1 prüft erlaubte Planfelder und Modellkennungen strikt. Neue Felder oder Modelle zunächst lesbar machen. Ein älterer HA-Stand darf kein inkompatibles Projekt erhalten. Bei unbekannter App-Version neue Funktionen nur als zentralen Entwurf speichern und vor der Freigabe eine Kompatibilitätsprüfung verlangen.
- Den bestehenden Plan unverändert laden können. Vor einer Migration Kundenverzeichnis und Standortrevision sichern. Für unveränderte Geräte keine geänderten Prüfsummen allein durch neue optionale Felder erzeugen.
- Gerätefähigkeiten, technische Sollwerte und Prüfergebnisse getrennt halten. Weitere Hersteller bekommen eigene Übersetzung und Prüfung. Keine frei eingegebenen Gerätebefehle aus dem Hausplan ausführen.

## Hersteller- und Projektreferenzen

- [Ausgangsstand 0.5.1](https://github.com/RicolaGH/shelly-onboarding/tree/a674c152c5827821d2e0d0b0c455fd3ce9a966d7)
- [Shelly 2PM Gen4 und Betriebsarten](https://shelly-api-docs.shelly.cloud/gen2/Devices/Gen4/Shelly2PMG4/)
- [Shelly Cover, Parameter und Kalibrierung](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Cover/)
- [Shelly Geräteidentifikation und Methoden](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Shelly/)
- [Shelly Wall Displays](https://www.shelly.com/de/pages/wall-display)
- [Home Assistant Labels](https://www.home-assistant.io/docs/organizing/labels/)
- [OWASP Session Management](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)
