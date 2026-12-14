# Hausplan einrichten · 0.8.0

Der Webplaner kann vor der Installation von Home Assistant laufen. Ein Standort hat ein privates Daten-Repository, einen freigegebenen Branch und eine schreibende HA-App. Der Programmcode bleibt in diesem öffentlichen Repository.

## Soll-Ist-Vergleich

**Ohne Hardware** öffne im Hausplan **Geräte simulieren**. Wähle 2PM Gen4 im Rollobetrieb, Pro Dimmer 1PM, Pro Dimmer 2PM oder Plus Smoke. Alle Beispielwerte sind erfunden und keine Einstellempfehlungen. Beim Rollo sind fünf Unterschiede zu sehen. Nach **Übertragung simulieren** bestätigt die Simulation fünf Änderungen. Mit **Neu prüfen** beginnt der Versuch wieder beim Ausgangszustand.

**Mit eigenen Sollwerten** wähle am Gerät **… → Soll-Ist-Vergleich**. Die Simulation nutzt die Vorgaben des aktuellen Hausplans einschließlich Entwurf und Einzelwerten. Nur die Ist-Seite ist simuliert. Sie ändert weder Hausplan noch Einrichtung, Passwort oder Gerätebestand. Bei einem unvollständigen Entwurf zuerst die angezeigten Planfehler beheben.

| Testfall | Erwartetes Ergebnis |
|---|---|
| Ausgangswerte | Sollwerte mit den simulierten Gerätewerten vergleichen. Felder ohne Vorgabe bleiben erhalten. |
| Firmwarewechsel | Neue und entfallene Felder sowie gegebenenfalls Formatänderungen prüfen. Unbekannte Felder bleiben unberührt. |
| Nur Lesen | Für abweichende Werte fehlt die Schreibmethode. |
| Rücklesen weicht ab | Nach dem simulierten Schreiben bleiben Unterschiede offen. |

**Mit Hardware** bietet die HA-App bei gebundenen Geräten ohne offenen Entwurf zusätzlich **Echtes Gerät · Nur lesen** an. Das Gerät muss im lokalen Einrichtungsverlauf fertig eingerichtet sein. Bei einem schlafenden Gerät nach dem Aufwachen erneut prüfen. Die App prüft die freigegebene Revision, Standort, Geräteidentität und Modellfamilie. Die erste lesbare Beobachtung dient lokal als Referenz für Firmware, Feldnamen, Datentypen und ausgewählte Methoden. Spätere Prüfungen vergleichen gegen diese erste Beobachtung. Die App meldet unbekannte Felder innerhalb der geprüften Komponenten. Der Betreiber muss sie vor der Aufnahme ins Profil prüfen. Die Verfügbarkeit einer Methode bestätigt keine zulässigen Grenzwerte.

Profil V1 umfasst die geplanten Felder von [Cover](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Cover/), [Light](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Light/) je Kanal und den [Smoke](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Smoke/)-Namen. Die HA-Meldefrist bleibt eine Planungsvorgabe. Live-Schreiben dieser Vorgaben und Hardwareabnahme stehen aus. Reguläre Einrichtungsaufträge bleiben davon unabhängig.

## Gerätesicherheit

0.8.0 ist für den ersten Test an einem einzelnen, zugänglichen Gerät vorgesehen. Das Update, das Speichern in der Zentrale und die Kopplung ändern keine Gerätepasswörter auf bestehenden Shellys. Nach bestätigtem Import setzen neue Einrichtungsaufträge das Passwort am Ende automatisch, soweit das Gerät die Funktion meldet. Bei unbestätigter Unterstützung bleibt der Auftrag offen. Erst nach erfolgreichem Modell- und Firmwaretest eine Serie einrichten.

### Kopplung je Standort

1. Beide Anwendungen aktualisieren. In der Zentrale die verschlüsselte Sicherung speichern. Je Standort müssen die Zentrale und die HA-App dasselbe private Haus-Repository und denselben Branch verwenden. Zentrale lokal öffnen, HA über einen vertrauenswürdigen Zugang verwenden. Keine Passwörter oder Kopplungsdaten in Screenshots, Tickets oder Chats teilen.
2. In der Zentrale am Standort **Gerätesicherheit** wählen. Neues Passwort automatisch generieren lassen oder 16 bis 64 druckbare ASCII-Zeichen eingeben. Mit Masterpasswort bestätigen. Die Zentrale speichert es im verschlüsselten Verzeichnis. Den Abgleich kontrollieren und eine neue verschlüsselte Sicherung getrennt vom Masterpasswort aufbewahren. **Passwort anzeigen** gibt es für 30 Sekunden frei. Manuell kopierte Werte verbleiben eventuell in der Zwischenablage.
3. In der HA-App unter **Hausplan → Gerätesicherheit** den Kopplungscode erzeugen. Innerhalb von zehn Minuten in der Zentrale für denselben Standort **Für HA verschlüsseln** wählen. Code einfügen, Masterpasswort bestätigen und das verschlüsselte Paket zurück in die HA-App kopieren. Nur ein selbst erstelltes Paket importieren. Ein Neustart oder neuer Code beendet die alte Kopplungsanfrage.
4. **Importieren und aktivieren** bestätigen. Beide Seiten sollten dieselbe Passwortversion zeigen. Der Kopplungscode enthält einen kurzlebigen öffentlichen Schlüssel. Die Übergabe nutzt X25519, HKDF-SHA256 und Fernet. Das Haus-Repository erhält keine Kennwörter oder Kopplungspakete. Die verschlüsselte zentrale Sicherung enthält die Zugangsdaten. Die HA-App speichert lokal einen verschlüsselten Datensatz und einen separaten Schlüssel im App-Datenverzeichnis. Wer beides lesen kann, kann die Daten entschlüsseln. HA-Backups und Administratorzugriff entsprechend schützen.
5. Mit einem bekannten Gerät den Zugriff testen. **Nur prüfen** ändert das Gerät nicht. Die App prüft die Kennung, den gemeldeten Schutz und die Anmeldung an einer geschützten Lesemethode. Nach einem Verbindungsabbruch erneut prüfen bzw. **Fortsetzen** wählen. Schlafende Rauchmelder müssen ggf. erneut aufgeweckt werden. Aufträge ohne Standortbindung bleiben außerhalb der Passwortverwaltung.

### Passwortwechsel und Wiederherstellung

Vor dem Wechsel eine Sicherung erstellen. In der Zentrale ein neues Passwort speichern, erneut sichern und koppeln. Die Zentrale hält genau einen Vorgänger bereit. In der HA-App unter **Abgeschlossene Einrichtungen → Gerät → Geräteschutz** zuerst prüfen und anschließend je Gerät **Von vorheriger Version wechseln** wählen. Bei einem anderen vorhandenen Passwort ist die manuelle Eingabe über HTTPS und eine ausdrückliche Bestätigung erforderlich. Erst den aktuellen Wechsel abschließen, bevor ein weiterer begonnen wird. Andere Clients mit Geräteanmeldung separat anpassen. Abweichende Zugangsdaten werden bei automatischer Einrichtung nicht überschrieben.

Beim Ausfall der HA-App die Zentrale für eine neue Kopplung nutzen. Bei Verlust der Zentrale das verschlüsselte Verzeichnis mit dem Masterpasswort wiederherstellen. Keine Rücksetzung von Geräten allein wegen eines fehlgeschlagenen Abgleichs. Die [Shelly-Anmeldung](https://shelly-api-docs.shelly.cloud/gen2/General/Authentication/) verwendet intern den Benutzer admin. Die lokale Gerätekommunikation läuft über HTTP im vertrauenswürdigen Installationsnetz. Digest ersetzt keine Transportverschlüsselung. MQTT benötigt eigene Zugangsdaten und Rechte.

## Gerätevorgaben

Ab 0.7.1 gelten die drei Ebenen für vier Gerätetypen. Zuerst Haus-App und Zentrale aktualisieren und in HA **GitHub abgleichen** wählen. Bestehende Rollladenstandards bleiben erhalten. Die neuen Modelle beginnen ohne Vorgaben.

1. In der Zentrale **Gerätestandards** oder auf der Kundenkarte **Technische Vorgaben** öffnen. Modell wählen und einzelne Felder setzen. Je Ebene und Gerätetyp gibt es einen eigenen Versionsstand.
2. Im Hausplan **Gerätevorgaben** wählen. Die Vorschau zeigt Änderungen je Modell und Gerät. Die Übernahme umfasst alle gezeigten Modellstände, auch für später ergänzte Geräte. Ausnahmen bleiben erhalten.
3. Am Gerät **… → Erweitert** öffnen. Eine Ausnahme über **Festlegen** eintragen oder per **Erben** entfernen. Bei **Gerätewert behalten** wird eine übergeordnete Vorgabe für dieses Feld ausgesetzt. Die Freigabe speichert aufgelöste Werte im privaten Standortplan. Format 4 wird benötigt, sobald neue Modellvorgaben hinzukommen.
4. Die HA-Ansicht liest die freigegebene Kopie ohne Zugriff auf die Kundendatenbank. 0.8.0 schreibt die neuen Vorgaben weder in Geräte noch in die HA-Discovery. Die bisherige Einrichtung bleibt davon getrennt.

### Pro Dimmer 1PM und 2PM

Je Ausgang lassen sich Verhalten nach Stromausfall, Eingangsmodus, Übergangsdauer, Mindesthelligkeit, Dimmgeschwindigkeit, Doppelklick, automatische Abschaltung mit Verzögerung, Nachtmodus mit Zeitfenster und Helligkeitsgrenze sowie Leistungsgrenze planen. Beim 2PM getrennt für Kanal 1 und 2. Die Eingabe für das Zeitfenster hat das Format `22:00-06:00` in Ortszeit. Hardware, Firmware, angeschlossene Last und unterstützte Eingangsmodi vor Anwendung prüfen. Siehe [Light](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Light/), [1PM](https://shelly-api-docs.shelly.cloud/gen2/Devices/Gen2/ShellyProDimmer1PM/) und [2PM](https://shelly-api-docs.shelly.cloud/gen2/Devices/Gen2/ShellyProDimmer2PM/).

### Plus Smoke

Als Sensorname kann der Geräte- oder Raumname geplant werden. Die HA-Meldefrist von 24 bis 168 Stunden ist eine Vorgabe für die Aktualität der MQTT-Daten. Bis zur späteren Übertragung gilt bei der Einrichtung weiter die bisherige Meldefrist im normalen Geräteformular. Der neue Sollwert unter **Erweitert** bleibt im Plan. Alarmierung und Stummschaltung sind nicht Teil der Vorgaben. Siehe [Smoke](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Smoke/).

## Rollo-Vorgaben

Die neuen Felder gelten für Shelly 2PM Gen4 im Rollladenprofil. 0.8.0 plant und speichert Sollwerte. Den Abgleich kannst du simulieren oder am eingerichteten Gerät lesend prüfen. Die bisherigen Geräteeinstellungen und der Einrichtungsstatus bleiben durch reine Änderungen dieser Vorgaben unverändert.

1. Vor dem Update Entwürfe prüfen und sichern. Die HA-App am Standort auf 0.8.0 aktualisieren und **GitHub abgleichen** wählen. Das erweitert die Kompatibilitätsmeldung um Format 4. Zentrale ebenfalls aktualisieren.
2. In der Zentrale **Gerätestandards** öffnen, gewünschte Felder festlegen und speichern. Bei Bedarf auf der Kundenkarte unter **Technische Vorgaben** abweichende Werte speichern. Neue Projekte in der Zentrale starten mit den aktuellen Vorgaben.
3. Im bestehenden Hausplan **Gerätevorgaben** öffnen. Betroffene Geräte, Einzelvorgaben und Versionsstände vergleichen. **In Entwurf übernehmen** kopiert die Vorgaben für diesen Standort. Eine spätere Änderung in der Zentrale erfordert erneut eine bewusste Übernahme. Die HA-Ansicht nutzt nur die freigegebene Standortkopie.
4. Über **… → Erweitert** am Rollo pro Feld wählen. **Erben** nutzt den Kundenwert und sonst den globalen Wert. **Gerätewert behalten** setzt eine übergeordnete Vorgabe aus. **Festlegen** speichert einen eigenen Wert, auch Aus oder eine zulässige Null. Ohne Vorgabe bleibt der Gerätewert erhalten. Zurück auf **Erben** entfernt die Ausnahme. Beim Duplizieren und in Serien bleiben Ausnahmen am ursprünglichen Gerät.
5. Bei **Hausplan freigeben** die Änderungen pro Rollo prüfen und bestätigen. Der private Plan enthält die beiden Vorgabestände, die Ausnahmen und die berechneten Sollwerte. Es werden keine Kundendaten anderer Standorte eingebettet. Nach Formatwechsel nur kompatible Versionen verwenden.

Die [Shelly Cover-Dokumentation](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Cover/) beschreibt getrennte maximale Öffnungs- und Schließzeiten, die Leistungsgrenze sowie Aktivierung, Richtung, Reaktion, Schwelle und Anlaufzeit der Hinderniserkennung. Die drei Zeitfelder akzeptieren 0,1 bis 300 Sekunden. Die tatsächliche Leistungsgrenze und Schwelle hängen von der Hardware ab. Wattwerte sind vorläufige Planwerte. Motor, Firmware und Kalibrierung müssen vor einer Anwendung vor Ort geprüft werden. Keine pauschalen Motorwerte voreingestellt.

## Mobile Plugs und Displays

1. Vor dem Update Entwürfe prüfen und den Stand des privaten Hausplans sichern. Zuerst die HA-App auf 0.8.0 bringen und **GitHub abgleichen** wählen. Beim Start mit erfolgreichem Abgleich oder beim manuellen Abgleich legt die App einmalig `house/compatibility.json` im privaten Standort-Repository an. Die Datei enthält ausschließlich App- und Formatversionen.
2. Zentrale 0.8.0 öffnen. Beim neuen Plug unter **+ Gerät → Einsatzart** zwischen Mobil und Ortsfest wählen. Neue mobile Plugs erhalten beim Übernehmen fortlaufende Kennungen wie P001. Der Prefix `shellies/Mobil/Plug/P001` bleibt beim Bearbeiten von Name und Einsatzraum erhalten. Jede Installation setzt hier einen eigenen MQTT-Broker voraus. Gemeinsame Broker erst mit standortübergreifender Namensregel nutzen.
3. Über **+ Display** die gewünschte Anzahl eintragen. Drei neue Displays im leeren Displaybestand ergeben D01 bis D03. Modell und Montageort können offenbleiben. Unter **Montageort offen** lassen sich die Geräte später einzeln zuordnen. Dashboard-Pfad ohne Host, Token oder Abfrageparameter angeben. Funktionen sind Planungswünsche. Die Stückliste zählt jedes Display einmal. Es gibt keine automatische Bestellung oder Einrichtung.
4. Die erste Übernahme eines mobilen Plugs oder Displays im Entwurf aktiviert Format 2. Die Freigabe prüft die gespeicherte Unterstützung am Standort. Bei fehlender Bestätigung den Entwurf im Tab offen lassen, die HA-App abgleichen und die Freigabe wiederholen. Keine ältere App mit einem bereits umgestellten Standort verwenden. Die Kompatibilitätsdatei bestätigt den letzten unterstützten Stand und erkennt keinen späteren Downgrade.
5. Nach Freigabe bleiben vergebene Kennungen auch nach Löschung reserviert. Bestehende Geräte behalten ihren Prefix. Die Umstellung bestehender ortsfester Plugs benötigt eine separate Migration. Ein Raumwechsel am mobilen Plug wird in 0.8.0 geplant. Der gezielte Abgleich der HA-Zuordnung folgt separat. Die allgemeine Planaktualisierung ist dafür gesperrt.

## Standort verbinden

1. Privates GitHub-Repository für das Haus anlegen und mit einer README initialisieren. Standardbranch ist `main`.
2. Einen auf dieses eine Repository beschränkten GitHub-Zugang mit **Contents: Read and write** bereitstellen. Beispiel für den Einzelstandort ist ein Fine-grained Personal Access Token. Für getrennten Widerruf separate Tokens für Webplaner und HA verwenden. Der Branch muss direkte Commits der jeweiligen Identität erlauben.
3. In der HA-App `house_repo` als `Eigentümer/Repository`, `house_branch` und `house_token` setzen. App speichern und neu starten. WLAN-, Geräte- und Brokerpasswörter bleiben im lokalen Verbindungsprofil. Bei leerem Repo ist die Funktion deaktiviert.
4. Über **Haus und Geräte planen** öffnen oder dieselbe Oberfläche separat betreiben. Der Freigabestand ist für beide identisch. **GitHub abgleichen** lädt ihn sofort in HA. Die App versucht den Abgleich auch automatisch etwa alle 90 Sekunden.

## Onlineplaner ohne Home Assistant

Aus dem Repository mit Python 3.12:

```sh
python -m venv .venv
.venv/bin/pip install aiohttp==3.13.3
export HOUSE_REPO='Eigentuemer/privates-haus'
export HOUSE_BRANCH='main'
read -rs -p 'GitHub-Token: ' HOUSE_TOKEN
export HOUSE_TOKEN
read -rs -p 'Planer-Passwort: ' HOUSE_PASSWORD
export HOUSE_PASSWORD
.venv/bin/python shelly_onboarding/planner.py
```

Der Server lauscht auf `127.0.0.1:8100`. Benutzername `planer`, eigenes Passwort mit mindestens 16 Zeichen. Für Zugriff über das Internet einen HTTPS-Reverse-Proxy auf diesem Host vorschalten. Zugangsdaten serverseitig hinterlegen. Browser und HA kommunizieren unabhängig mit ihrem jeweiligen Server. Alternativ lässt sich das App-Dockerimage mit dem Einstiegspunkt `python /app/planner.py` und den gleichen Umgebungsvariablen nutzen. Im Container `HOUSE_BIND=0.0.0.0` setzen und den Port auf dem Host nur an Loopback bzw. das interne Proxy-Netz binden. Ein Webplaner pro Standort. Für mehrere Kunden und Standorte mit einem Betreiberzugang gibt es die [Service-Zentrale](portal/README.md).

## Funktionsbezogene MQTT-Prefixe ab 0.5.1

Neue Geräte verwenden die Regel **Funktion oder Nummer**. Der Montageort bestimmt Etage und Raum. Der vollständige Gerätename bleibt sichtbar.

| Gerätename | MQTT-Prefix |
|---|---|
| Rollo_Schlafzimmer | `shellies/Erdgeschoss/Schlafzimmer/Rollo/1` |
| Rollo_Bad_2 | `shellies/Erdgeschoss/Bad/Rollo/2` |
| Rollo_Wohnküche_Süd_links | `shellies/Erdgeschoss/Wohnkueche/Rollo/SuedLinks` |

Die automatische Endung entfernt den kompletten Vorsatz aus Geräteart und Raum einschließlich Unterstrich. Ein frei gewählter Name ohne diesen Vorsatz wird als Ganzes normalisiert. Der geprüfte Prefix wird bei Übernahme als fester Prefix im bisherigen Planformat gespeichert. Spätere Änderungen am Anzeigenamen ändern ihn nicht von selbst. Über **Bearbeiten → MQTT-Namensregel** lässt sich bei ungebundenen Geräten wieder **Funktion oder Nummer** wählen.

- Für neue Geräte **Serie** wählen und die zusätzliche Anzahl je Raum eintragen. Nach **Vorschau prüfen** die Namen direkt bearbeiten. Gleiche Endungen im selben MQTT-Pfad blockieren die Übernahme.
- Bereits vorhandene Geräte über **Namen & MQTT** bearbeiten. Kontrolliere die Auswahl und die bisherigen und neuen Prefixe. **Alle ohne festen Prefix markieren** wählt die bisher automatisch benannten Positionen aus. Eine Namenseingabe markiert die jeweilige Zeile. Gebundene Geräte stehen hier nicht zur Auswahl.
- **In Entwurf übernehmen** ändert nur den Entwurf. Nach Kontrolle **Hausplan freigeben**. Prüfe vor dem Wechsel, ob bereits externe Automationen auf die alten Pfade verweisen.
- In der Raumansicht lassen sich Räume einzeln einklappen. Das Menü **•••** enthält die Aktionen für Räume und Geräte. Modell- und Statusfilter betreffen die Anzeige. Die Stückliste zählt weiterhin den gesamten Plan.

## Planung mit Version 0.5.1

- **Räume** gruppiert Geräte nach Etage und Montageort. Unter jedem Gerät stehen die Kanäle mit ihrem Zielraum. **+ Gerät** in einer Raumzeile übernimmt den Montageort.
- **Geräte** zeigt alle Planpositionen alphabetisch. **Duplizieren** kopiert Modell, Einstellungen und Kanäle in ein bearbeitbares Formular. Name und MQTT-Prefix werden neu vorgeschlagen. Kontrolliere abweichende Zielräume und benutzerdefinierte Kanalnamen.
- **Serie** am Gerät oder **Serie planen** neben einer Vorlage öffnet die Mengenauswahl je Montageort. Für einen Durchgang sind bis zu 100 Geräte möglich. Beim Kopieren folgen lokale Kanäle dem neuen Montageort. Explizit abweichende Zielräume bleiben bestehen. **Vorschau prüfen** validiert die gesamte Serie gegen den Entwurf. Die Übernahme fügt alle geprüften Geräte gemeinsam zum Entwurf hinzu. Die Freigabe prüft zusätzlich die Bindungen im GitHub-Bestand.
- **Stückliste** zählt pro Hersteller und Modell die geplanten und fertig eingerichteten Geräte. Ein 2PM zählt einmal. Die offene Menge sagt nichts darüber aus, was bereits bestellt oder auf Lager ist. Der Raumfortschritt zählt ebenfalls fertig gemeldete Geräte. Der Status „Geprüft“ setzt zusätzlich einen passenden Planstand, eine gemeldete Prüfung und die Bestätigung vor Ort voraus.
- Ungebundene Geräte und leere Räume lassen sich nach Bestätigung aus dem Entwurf entfernen. Verweise auf den Montageort oder einen Kanal-Zielraum blockieren die Raumlöschung. Vor der Freigabe verwirft **Stand neu laden** den gesamten Entwurf.
- Die Zentrale bietet persönliche, kundenübergreifende Vorlagen. In Home Assistant sind nur die eingebauten Vorlagen verfügbar. Der Hersteller wird über den Modellkatalog ermittelt. Das Hausplan-Format bleibt unverändert. Unterstützt sind derzeit ausschließlich die bisher aufgeführten Shelly-Modelle.

## Planen und ausführen

- Etage und Raum erfassen, bei Bedarf bereits vorhandene HA-Bereichs-ID eintragen. Optionale SSID, Broker und TLS-Vorgabe werden bei der Einrichtung gegen das lokale Profil geprüft.
- Bei neuen 2PM Gen4 wählt **Rollo** automatisch den Rollladenbetrieb. Die übrigen Gerätearten verwenden zwei Schalter. Bestehende abweichende Kombinationen bleiben separat einstellbar.
- Der Namensvorschlag kombiniert Geräteart und Montageort, etwa `Rollo_Gästebad`. Weitere gleiche Namen erhalten eine Nummer. Eigene Eingaben bleiben erhalten. Zum erneuten Vorschlagen das Feld leeren und verlassen.
- Neue Planpositionen übernehmen den Etagennamen ohne automatische Abkürzung ins MQTT-Topic. Bestehende Positionen und feste Prefixe behalten ihr Format. Für dieselbe Oberfläche in beiden Zugängen beide Installationen aktualisieren.
- Modell, Montageort und Geräteart auswählen. Kanäle können eigene Namen und Zielräume bekommen. Je nach Modell stehen Schalter-/Rolloprofil, Einschaltverhalten, Plug-LED oder Meldefrist zur Auswahl. Die Vorschau zeigt den MQTT-Prefix. Mit **In Entwurf übernehmen** und abschließend **Hausplan freigeben** speichern. Ein lokaler Entwurf wird im verwendeten Browser wiederhergestellt, sofern seine Basisrevision noch passt.
- Im Werks-WLAN **Aus Hausplan einrichten** wählen oder im Hausplan-Abschnitt Ziel-IP und MAC angeben. Nur kompatible, freie Positionen werden angeboten. Die HA-App prüft die tatsächliche Identität und pinnt den Planstand am Auftrag. Der bestehende Einrichtungsablauf übernimmt Firmware, Konfiguration und MQTT-Discovery.
- **Gerätebestand** zeigt den letzten übermittelten Stand. Automatisch eingerichtete Zusatzgeräte werden mit ihren bekannten Planfeldern unter ihrer MAC nachgetragen. **Als Planposition vorbereiten** übernimmt sie in den Entwurf. Nach Freigabe und Abgleich lässt sich unter **Geplante Geräte prüfen** eine vorhandene Einrichtung mit dieser Position verbinden. Das Schreiben späterer Änderungen wird dort eigens ausgelöst.
- **Einstellungen prüfen** vergleicht unter anderem Prefix, MQTT-Verbindungsparameter, Namen, Schaltzustand nach Stromausfall und verwaltete LEDs. Bei einer Abweichung die Werte im Bestand vergleichen. Unterstützte Ist-Werte können in den Planentwurf übernommen werden. **Funktion vor Ort bestätigen** dokumentiert die separate Abnahme. Rauchmelder für eine aktive Abfrage aufwecken. Automatische Fahrten und Kalibrierungen sind keine Abnahmetests.
- `house_inventory` steuert den zusätzlichen Import bereits in HA registrierter Shellys mit eindeutiger MAC. Diese erscheinen als Kandidaten. Der Eintrag bescheinigt weder eine Provisionierung mit diesem Tool noch eine Modellprüfung. Geräte außerhalb von HA und dem Onboarding sind erst nach aktiver Zuordnung erfasst.
- Ein freigegebener Plan löst keine selbsttätige Rekonfiguration aus. Zur Umbenennung gebundener Geräte den bisherigen technischen Prefix beibehalten, den der Editor beim Bearbeiten einträgt. Ein Wechsel zwischen Schalter- und Rollobetrieb eines bereits gebundenen Geräts benötigt eine separate Migration der Entitäten.

## Daten und Betrieb

`house/plan.json` enthält den vollständigen freigegebenen Standort als atomare Version (Schema 1). `house/inventory.json` enthält die letzte Beobachtung je Hardware-ID. Der Webplaner schreibt den Plan, die HA-App den Bestand. Dateien werden mit der zuvor gelesenen GitHub-Dateiversion geschrieben. Bei konkurrierenden Freigaben muss der Plan neu geladen werden. Die App hält Auftrag, Planstand, Hardwarebindung und Rückmeldungen lokal vor. Nach einem Verbindungsabbruch synchronisiert sie erneut, ohne das Gerät nochmals einzurichten. Dafür das Datenverzeichnis der HA-App in die regulären Backups aufnehmen.

Die Einstellung gilt für einen einzelnen HA-Schreiber im Standort. Das Daten-Repo enthält Hausstruktur, Hardwarekennungen und Gerätenamen. Nur privaten Zugriff gewähren. Der Onlinezugang ist für den eigenen Standort gedacht. Kein Hosting oder Kundenkonto ist für dieses Release vorgegeben.
