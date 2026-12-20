# Anno 117 Planner

![Thumbnail](thumbnail_de.jpg)

*[English version](README.md)*

Ein Desktop-Planer für **Anno 117: Pax Romana**, einschließlich *Verheißung des Vulkans*, *Das Hippodrom* und *Erwachen des Deltas*. Die App läuft unter Windows und Linux und kommt mit allen 12 Sprachen des Spiels.

Zunächst beschreibst du dein Reich: Inseln, Wohnhäuser, Items, Entdeckungen, Schutzpatrone. Die App berechnet daraus jede Produktionskette, Gebäudezahl, jedes Attribut, jede Handelsroute und alle Unterhaltskosten. Sie kann diesen Plan auch mit deinem laufenden Spielstand vergleichen.

| Reiter | Wofür | Ändert deinen Plan? |
|---|---|---|
| **Statistiken** | Die Produktion deines Spielstands, live während des Spielens. | Nein |
| **Rechner** | Dein Plan: Inseln, Wohnhäuser, Produktionsketten, Importe, Handelsrouten, Unterhaltskosten. | Das *ist* dein Plan |
| **Werkstatt** | Werkzeuge zum Ausprobieren: Produktionsketten, Item-Effekte, Kacheleffizienz, Händler, Schiffe, Forschung. | Nur Handel und Forschungsplaner können etwas ändern |
| **Wiki** | Nachschlagewerk aus den Spieldateien: Stadtstatus, Gottheiten, Items, Fruchtbarkeiten, Inseln, Errungenschaften, Ruhmeshalle, Quests, Jahreszeiten, Feste, Rivalen, Kaiser. | Nein |

Fast alle Daten stammen direkt aus den Spieldateien, ausgelesen mit dem [Asset Extractor](https://github.com/anno-mods/asset-extractor). Was nicht in den Dateien steht, ist aus dem Spiel übertragen oder geschätzt. All das steht unter [Schätzungen und Unbekanntes](#schätzungen-und-unbekanntes).

---

## Inhalt

1. [Installation](#installation)
2. [Dein erster Plan in fünf Minuten](#dein-erster-plan-in-fünf-minuten)
3. [Wie die Teile zusammenspielen](#wie-die-teile-zusammenspielen)
4. [Das Hauptfenster](#das-hauptfenster)
5. [Spieleinstellungen](#spieleinstellungen)
6. [Spielstand-Import](#spielstand-import)
7. [Austauschdateien](#austauschdateien)
8. [Statistiken](#statistiken)
9. [Rechner](#rechner)
10. [Handelsrouten](#handelsrouten)
11. [Werkstatt](#werkstatt)
12. [Wiki](#wiki)
13. [Schätzungen und Unbekanntes](#schätzungen-und-unbekanntes)
14. [Einschränkungen](#einschränkungen)
15. [Für Entwickler](#für-entwickler)
16. [Danksagung](#danksagung)

---

## Installation

1. Das Release-Archiv in einen beliebigen Ordner entpacken.
2. `Anno117Planner.exe` (Windows) oder `Anno117Planner` (Linux) starten.

Eine Installation ist nicht nötig, und das Spiel muss nicht laufen, außer für die Live-Statistiken.

Plan und Einstellungen speichert die App beim Schließen automatisch:

* Windows: `%APPDATA%\Anno117Planner`
* Linux: `~/.config/Anno117Planner`

**Updates:** Beim Start fragt der Planer bei GitHub nach einer neueren Version (abschaltbar mit **☰ → Beim Start nach Updates suchen**). Gibt es eine, erscheint oben ein Knopf **Update**: er zeigt, was sich geändert hat, und lädt das Archiv in deinen Download-Ordner. Schließe den Planer und entpacke es in einen neuen Ordner oder über den alten; Pläne und Einstellungen bleiben, wo sie sind. **☰ → Nach Updates suchen…** fragt jederzeit. Gesendet wird nur die Anfrage nach der neuesten Version.

---

## Dein erster Plan in fünf Minuten

1. Öffne **Einstellungen** (oben rechts). Wähle deine Schwierigkeits-Voreinstellung und hake DLCs ab, die du nicht besitzt (das braucht einen Neustart).
2. Klicke im **Rechner** auf **+ Insel hinzufügen**. Gib einen Namen ein, wähle die Region und hake die Fruchtbarkeiten und Vorkommen der Insel an.
3. Trage auf der Kachel jeder Bewohnerstufe die Zahl der Wohnhäuser ein. Bewohner, Arbeitskraft, Attribute, Stadtstatus, Einkommen und benötigte Gebäude erscheinen sofort.
4. Öffne die Ansicht **Produktionsgebäude**. Dort wählst du für jede Ware die Herkunft und fügst über den Knopf **Produktivität** Items hinzu.
5. Markiere deine Forschungen unter **Werkstatt → Forschungsplaner** und setze deinen Schutzpatron unter **Inseleffekte**. Alle Zahlen werden neu berechnet.

---

## Wie die Teile zusammenspielen

**Der Plan** ist das Herzstück: die Inseln und alles, was auf ihnen eingestellt ist, die Spieleinstellungen, Entdeckungen, Schiffsvorlagen und der Handel. Diese Eingaben verändern ihn:

| Du änderst das | ...und das folgt |
|---|---|
| **Einstellungen**: Schwierigkeit, Entdeckungen, dominanter Schutzpatron, Vulkan an/aus, Jahreszeiten in Aegyptus | Jede Berechnung im Rechner. Werkstatt-Werkzeuge und Wiki-Seiten, die Werte deines Plans nutzen, ziehen gleich. |
| **Forschungsplaner**: Entdeckungen als erforscht markieren | Dieselbe Entdeckungsliste wie in den Einstellungen, also ändern sich Rechner, Schiffswerte und Reichweitenboni. |
| Seite **Handel**: Spieleinstellungen auf dieser Seite | Sie *sind* die Schwierigkeitseinstellungen des Plans, also ändert sich auch der Rechner. |
| Seite **Handel**: **An den Rechner senden** | Die Waren decken den Bedarf auf diesen Inseln. Gebäude, Vorprodukte und Importe schrumpfen um die gehandelten Waren, und der Preis geht von der Bilanz ab. |
| **Rechner**: Import von einer anderen Insel | Der Lieferant produziert mehr, und unter **Handelsrouten** erscheint eine Route. |
| **Rechner**: Bewohner und ihre Bedürfnisse | Der **Forschungsplaner** kann sein Wissen pro Minute daraus übernehmen. |
| **Statistiken**: **An Rechner senden** | Fügt dem Rechner die Ansicht **Im Spiel (Pipe)** hinzu. Berechnungen ändern sich nicht. Dient nur zum Abgleich ist/soll. |
| **Gebäude-Sandkasten**: Item-Setup als Favorit markieren | **Produktionsketten** und **Kacheln pro Ware** können damit rechnen. Beim Rechner kommt sie nie an. |
| **Wiki → Errungenschaften**: als erreicht abhaken | Dein Ruhm in **Wiki → Ruhmeshalle**. |

Diese Einstellungen ändern absichtlich nichts anderes: der **Gebäude-Sandkasten** (außer seinen Favoriten), der **Flotten-Testbereich**, Belohnungen in der **Ruhmeshalle** und alle Eingabefelder auf Wiki-Seiten (Hingabe, Romanisierung, Attributwert).

Die Wiki-Seite **Feste** dient nur dem Nachschlagen. Damit ein Fest zählt, hakst du es im Rechner unter **Inseleffekte → Feste** an.

**Was wo gespeichert ist,** ist wichtig, wenn du einen Plan weitergibst:

| In der Plandatei | In den App-Einstellungen auf deinem PC |
|---|---|
| Inseln, Wohnhäuser, Items, Importe, gebaute Gebäude | Sprache, Fensteraufteilung |
| Schwierigkeit, Entdeckungen, Schutzpatrone, Vulkan an/aus, Jahreszeiten in Aegyptus | Auf der Seite Handel gewählte Waren, Spielphasen der Händler |
| Schiffsvorlagen, Routen, Kartenpositionen, Häfen | Gebäude-Sandkasten und Flotten-Testbereich |
| Gesendeter passiver Handel, Besuchszeiten der Händler und Häfen der Statthalter | Erreichte Errungenschaften, Belohnungen der Ruhmeshalle |
| Verknüpfungen zwischen Planinseln und Spielinseln | |
| Daten von Austauschdateien, die der Planer aufbewahrt, ohne sie zu nutzen | |

Ein weitergegebener Plan rechnet genauso, auch mit gesendetem Handel. Die andere Person sieht nur deine Sandkasten-Setups und Warenauswahl nicht.

---

## Das Hauptfenster

* **Die Reiter** liegen oben.
* **Die Sprachauswahl** (oben rechts) stellt alle Texte auf einmal um. Namen von Waren, Gebäuden und Bewohnern kommen aus dem Spiel.
* **Einstellungen** öffnet die [Spieleinstellungen](#spieleinstellungen).
* **Menü ☰:** **Neuer Plan**, **Plan öffnen …**, **Plan speichern unter …** (eine `.json`-Datei, zum Weitergeben oder für mehrere Pläne), der [Spielstand-Import](#spielstand-import), die [Austauschdateien](#austauschdateien) und **Über** (App-Version, Version der Spieldaten, Exportdatum).

Die meisten Werte haben einen Tooltip, der zeigt, wie sie berechnet werden oder woher sie kommen. Wenn dich eine Zahl überrascht, fahre zuerst mit der Maus darüber.

---

## Spieleinstellungen

Diese Einstellungen gelten für den ganzen Plan.

* **Voreinstellungen und Schwierigkeit:** Bedürfnisverbrauch, Unterhaltskosten, Grundsteuern, Nachschub der Händler, passiver Handel (Vorrat und Budgets), Handelspreise, Fruchtbarkeiten und Rohstoffe. Die Voreinstellungen entsprechen den Schwierigkeitsgraden des Spiels, und jeder Wert lässt sich auch einzeln setzen.
* **Entdeckungen:** hake an, was du erforscht hast, mit Suche, **Alle auswählen** und **Keine auswählen**. Wiederholbare Entdeckungen bekommen zusätzlich eine **Anzahl erforscht**. Der Forschungsplaner bearbeitet dieselbe Liste und ist meist bequemer. Hier stehen nur Entdeckungen mit Wirkung auf Produktion oder Bewohner.
* **Religion:** der **dominante Schutzpatron** deines Reiches. Sein dominanter Effekt wirkt auf allen Inseln. **Wiederaufbau der Pyramide abgeschlossen:** die restaurierte Pyramide gibt jeder Insel Glauben (Aegyptus +1.500, Latium +800, Albion +500, seit Spielversion 3.0.2), bis zu dem die Hingabe an den Schutzpatron der Insel steigt; außerdem erfüllt sie das Pyramiden-Bedürfnis der Priester und Gymnasiarchen auf jeder Insel in Aegyptus.
* **Vulkan (Latium):** den Ausbruchszyklus einrechnen.
  * **Vulkanerde-Stufe** vervielfacht den Effekt.
  * **Berechnen mit** einer Phase oder dem Durchschnitt über den Zyklus.
  * Die Phasendauern lassen sich an dein Spiel anpassen.
  * Sie bestimmt auch, wie viel des Obsidian-Vorkommens die Ausbrüche auffüllen.
* **Jahreszeiten (Aegyptus):** die Jahreszeiten des Nils als Durchschnitt über das Jahr einrechnen. Die Flut verändert die Leistung der Gebäude in der Schwemmlandzone.
* **DLCs:** schalte ab, was du nicht besitzt/nutzt. Waren, Gebäude, Items, Entdeckungen und Regionen daraus verschwinden nach einem Neustart aus der ganzen App.

---

## Spielstand-Import

Lies den Stand deines Spiels aus einem Spielstand (`.a8s`), statt ihn einzutippen. Im ☰-Menü:

* **Spielstand als neuen Plan importieren…** baut einen Plan aus dem Spielstand und speichert ihn als neue Plan-Datei.
* **Spielstand in diesen Plan übernehmen…** aktualisiert den offenen Plan mit dem, was im Spiel steht.

Was ein Spielstand mitbringt: deine Inseln mit ihren Namen, die gebauten Gebäude mit Items, Aquädukten, Modulen und Gebäuden in Reichweite, Wohnhäuser, Schutzgötter und Hingabe, Fruchtbarkeiten, Inselgröße und Kartenlage (jede Insel, auch die der Statthalter und Händler: auf einer Zufallskarte erkennt der Planer Kartenvorlage und Inselgröße an den Lagen der Inseln und gibt jeder Insel ihren Platz), Häfen und Anleger, den Prachtrang deiner Amphitheater und Hippodrome, die Stufe des Vulkanbodens mit den freigeschalteten Effekten des Vulkans, jeden gebauten Produzententyp (der produktivste deckt den Bedarf, die anderen behalten ihre gebaute Anzahl als feste Gebäude; bekommt die Insel die Ware auch per Route, gilt das für alle, und die Lieferanten bringen den Rest), die Endfabriken von Baumaterialien als Baumaterial der Insel, erforschte Entdeckungen, den dominanten Schutzgott, den abgeschlossenen Wiederaufbau der Pyramide, abgeschaltete Bedürfnisse und deine Handelsrouten: als Lieferanten mit Schiffsvorlagen und so, wie sie sind, für die Ansicht **Im Spiel** der [Handelsrouten](#6-im-spiel). Lädt eine Route an der Insel eines Statthalters, wird diese Insel zum Lieferanten: jede Insel eines Statthalters für sich, mit dem, was ihre eigenen Produktionsgebäude herstellen (das Angebot des Statthalters nur, wo keine seiner Inseln die Ware herstellt). Lädt eine Route an der Insel eines Drittanbieter-Händlers (Manx, Valeria, …), wird der Händler zum Lieferanten mit dem, was sein Lager nachfüllt, zu den Preisen des Händlers.

Wie aus den Routen Lieferanten werden, je Ware:
* **Reihenfolge:** Eine Insel bekommt die Ware von den Stationen, an denen das Schiff vor ihr lädt, in der Reihenfolge des Ladens: zuerst die seit der letzten Station, die die Ware entladen hat, dann die Reste der davor. Jeder Lieferant gibt **bis zu seinem Überschuss** (was seine gebauten Gebäude über den Bedarf der eigenen Bewohner und der zuerst belieferten Inseln hinaus herstellen), der letzte deckt den Rest. Die eigenen Bewohner gehen also immer vor, und ein zweiter Produzent springt erst ein, wenn beim ersten nichts mehr übrig ist.
* **Inselhopping:** Eine Station, die die Ware entlädt und wieder lädt, behält, was sie braucht, und gibt den Rest weiter. Die Inseln danach werden über sie beliefert.
* **Waren, die eine Route nie verschifft:** Eine Ware, die nur auf der Route steht, damit das Schiff einen bestimmten Pier anläuft (Geisterware), oder ein Slot, dessen Ladeinsel die Ware nie hat, ergibt keine Lieferung. Der Spielstand speichert keinen Pier, beide sehen also gleich aus. Der Import nennt solche Routen am Ende und markiert in der Austauschdatei jeden Slot einer solchen Ware auf der Route mit `ghost: true`, wie es das Format festlegt. Als Geisterware gilt eine Ware, wenn die ladenden Inseln sie nicht herstellen, keine Route sie dorthin bringt und die aufgezeichneten Besuche der Route andere Waren bewegt haben, diese aber nie.
* **Statthalter und Händler:** Mehrere Inseln von Statthaltern oder Händlern vor dem Empfänger liefern in derselben Reihenfolge, jede bis zu dem, was sie herstellt oder nachfüllt. Beliefert eine solche Insel mehrere deiner Inseln, teilen sie sich ihre Menge.
* **Exporte:** Eine Ware, die deine Schiffe an einem Gebiet ohne Spieler entladen (Insel eines Statthalters, Bauprojekt eines Händlers), ist Bedarf der Inseln, die sie laden, gemessen an den aufgezeichneten Besuchen der Route. Die Spalte Produktion zeigt sie als Export.
* **Mehrere Waren auf einer Route** bekommen je ihre eigenen Lieferanten; mehrere Routen zur selben Insel fügen ihre in Routenreihenfolge an.

Reihenfolge und Mengen kannst du danach mit **Von mehreren Inseln importieren…** ändern.

**Was in Reichweite ist**, misst der Import aus dem Spielstand, je Gebäudetyp und je Stufe:

* Für Produktionsgebäude: der Anteil der Gebäude eines Typs, den jedes Item, jeder Radiuseffekt, das Aquädukt und das Modul erreicht (z. B. 62 % der Haferfarmen am Aquädukt). Das Produktivitätsfenster zeigt ihn unter **In Reichweite** und lässt ihn ändern.
* Für Wohnhäuser: der Anteil der Wohnhäuser jeder Stufe in Reichweite jedes öffentlichen Gebäudes, jedes Radiuseffekts von Gebäuden (Epicure of Water, Schreine, Feuerwachen, …, auch die negativen) und der Villen mit Items für Wohnhäuser. Sie fließen in die Abdeckung und die Flächeneffekte der Stufe ein, so dass die berechneten Attribute dem Spiel näher kommen.

**Übernehmen** findet die Inseln deines Plans über die Spielinsel (ab der ersten Übernahme) oder über Region und Name und fügt Inseln hinzu, die der Plan noch nicht hat. Es übernimmt immer die gebauten Gebäude mit ihrer Item-Ausstattung und dem, was in Reichweite ist, Schutzgötter und Hingabe, Fruchtbarkeiten, Inselgröße und -lage, Häfen, Prachtränge, den Vulkan und die Forschung. Statthalter-Häfen, die die Routen des Spielstands nutzen, kommen hinzu, wenn der Plan sie noch nicht hat, und die Handelsrouten des Spielstands ersetzen die der Ansicht **Im Spiel**. Im **Schutzmodus** (Standard) bleiben deine geplanten Wohnhäuser, Lieferanten, Exportziele und Bedürfnis-Auswahl, wie sie sind. Schalte ihn in den Einstellungen aus, um auch die Wohnhäuser aus dem Spielstand zu nehmen, ebenso die Lieferanten und Exportziele seiner Inseln, wie seine Routen sie ergeben, mit den Schiffsvorlagen und den Schiffen je Inselpaar: Was ein früherer Spielstand gegeben hatte und die Routen nicht mehr befördern, fällt weg; was du selbst für eine Ware eingestellt hast, die keine Route befördert, bleibt.

**Autosaves:** Hake unter **Einstellungen → Spielstand-Import** **Neue Autosaves automatisch übernehmen** an, wähle deinen Spielstand-Ordner (`Dokumente\Anno 117 - Pax Romana\accounts\…`) und ein Intervall. Der Planer übernimmt dann den neuesten Autosave, sobald das Spiel einen neuen geschrieben hat.

**Werkzeuge:** Zum Dekodieren braucht es zwei freie Werkzeuge der Anno-Modding-Community, RdaConsole und FileDBReader, sowie die .NET-Laufzeit. **Der Planer installiert .NET nicht für dich:** Falls du es noch nicht hast, lade das Installationsprogramm der **.NET Desktop Runtime (x64)** von https://dotnet.microsoft.com/download/dotnet herunter und führe es aus (Version 6 oder neuer, empfohlen ist .NET 8 oder neuer; die Laufzeit genügt, das SDK brauchst du nicht), und starte den Planer danach neu. Unter **Einstellungen → Spielstand-Import** siehst du, ob sie gefunden wurde; der Knopf **.NET 8 holen** öffnet die Download-Seite. Beim ersten Import bietet der Planer an, die Werkzeuge von GitHub zu laden, oder du wählst, wo du sie aufbewahrst; ihre Pfade lassen sich unter **Einstellungen → Spielstand-Import** ändern. Ein Spielstand aus dem späten Spiel braucht etwa eine halbe Minute. Die Inseln bekommen ihre Namen aus dem Spiel: die, die du ihnen gegeben hast, sonst die Standardnamen des Spiels, auch die von Rivalen übernommener Inseln.

---

## Austauschdateien

Eine Austauschdatei trägt einen Plan zwischen Werkzeugen: diesem Planer, dem Anno-117-Rechner (anno-117-calculator) und Programmen, die Spielstände auslesen. Das Format ist das [Anno 117 savegame exchange format](https://github.com/anno-mods/anno-117-savegame-exchange-format); der Planer liest und schreibt Formatversion 1.0 (Version `v1.0.0`) und liest jede 1.x-Datei. Im ☰-Menü:

* **Austauschdatei importieren …** liest eine Datei, nennt, was ersetzt würde, und ersetzt nach deiner Bestätigung den offenen Plan. Deine App-Einstellungen (Sprache, DLCs, Sandkasten) bleiben.
* **Austauschdatei exportieren …** schreibt den offenen Plan.

**Unterwegs geht nichts verloren.** Was der Planer nicht abbildet (Notizen und geplante Zahlen des Rechners, eigene Daten anderer Werkzeuge, unbekannte Gebäude oder Regionen einer neueren Spielversion, Handelsrouten, aufgezeichnete Besuche, Verlauf), bleibt bei seiner Insel in der Plandatei und wird beim Export zurückgeschrieben. Löschst du eine Insel, gehen ihre Daten mit; benennst du sie um, bleiben sie. Wo du im Planer etwas änderst, gilt deine Änderung.

**Was übernommen wird:** Inseln mit ihrer Spielinsel, Wohnhäuser, gebaute Gebäude, Baumaterialien, Items, Aquädukte, Module, Reichweitenanteile, Bedürfnis-Auswahl, Fruchtbarkeiten, Schutzgötter und Hingabe, gewählte Hersteller, Lieferanten, Häfen, Kartenpositionen, Abdeckungen, Entdeckungen, Schwierigkeit, Vulkan und Jahreszeiten, Flotte, Häfen der Statthalter, Schifffahrt und passiver Handel. Eine vom Planer geschriebene Datei ergibt genau denselben Plan zurück.

**Messwerte eines Spielstands:** Nach einem [Spielstand-Import](#spielstand-import) trägt der Export auch, was der Spielstand gemessen hat: Einwohner je Stufe, die Items in Villen und Officia mit ihrer Lage, das Modul jeder Farm, den Anteil eines Gebäudetyps, den ein Reichweiteneffekt erreicht, die vollständige Liste der Fruchtbarkeiten jeder Insel deine Handelsrouten mit Stationen, Slots und Schiffen, die Lieferungen, die die Inseln aufgezeichnet haben, den Mindestbestand jeder Insel und den Statistikverlauf des Spielstands: Bestand, Produktion und Verbrauch jeder Ware je Insel über die letzten zwei Stunden Spielzeit (12 Messpunkte). Lieferanten, wie die Routen sie ergeben, sind als *gemessen* markiert: ihre Mengen sind die Aufteilung des Bedarfs durch den Planer, keine Mindestmengen. Änderst du die Lieferanten einer Insel, sind sie *geplant*. Eine Datei des Spielstand-Programms des Layout-Tools bringt diese ebenfalls mit; der Planer macht aus den gemessenen Reichweitenanteilen die Anteile des Produktivitätsfensters.

**Verlauf und Live-Werte** sind Messwerte und bleiben, wie sie sind: Der Planer leitet sie nie aus dem Plan ab. Ein Spielstand-Import oder -Abgleich erneuert den Verlauf der Inseln im Spielstand und behält den Rest. Solange der Tab [Statistiken](#statistiken) mit dem Spiel verbunden ist, schreibt der Export die aktuellen Werte des Spiels für jede mit ihrer Spielinsel verknüpfte Insel als Live-Werte der Datei (Produktion, Verbrauch, Idealwerte, Gebäude, Produktivität; einen Bestand sendet das Spiel nicht). Ohne Verbindung oder mit einer Aufzeichnung bleiben die Live-Werte der Datei, wie sie kamen.

**Der Bericht** nach einem Import oder Export nennt in sechs Gruppen, was nicht genau übernommen wurde:

* *In der Datei ungültig: repariert oder weggelassen:* Teile, die ein toleranter Leser annehmen darf, obwohl das Format sie nicht erlaubt, etwa eine Abdeckung über 100 %, eine Zahl der Handelsplätze als Text, eine Verlaufsreihe ohne Einheit oder ein Lieferant, der zugleich Insel und Statthalter ist. Der Planer repariert sie (100 %, die Zahl) oder lässt sie weg, damit sein eigener Export wieder eine gültige Datei ist.
* *Abweichend von der Berechnung der Datei:* Einwohner, Gebäude und Importe der Datei gegen die des Planers (mehr als 1 % oder 0,1 auseinander).
* *Nicht verwendet:* etwa zwei Standardlieferanten für eine Ware, Lieferungen einer Ware, die die Insel auch selbst herstellt (der Planer importiert sie dann ganz), Entdeckungen, die ein Rechner nur anwendet.
* *Angenähert:* etwa Wohnhäuser nach Gebäude, die von denen nach Stufe abweichen, die Modul-Regel (ein Modul zählt für einen Gebäudetyp, wenn mehr als die Hälfte seiner Gebäude eines hat), Lieferanten, die keine Insel des Plans sind (bei Händlern gekauft).
* *Unverändert aufbewahrt und zurückgeschrieben* und *Nicht in der Datei*.

Wunder: Die Hingabe aller Inseln, die eine Gottheit verehren, zählt zusammen, wie im Spiel. Drei Inseln mit 1500 schalten ein Wunder ab 4000 frei wie eine Insel mit 4500.

---

## Statistiken

Die Produktion deines Spielstands während des Spielens, aufgebaut wie die Statistikansicht im Spiel. Dieser Reiter liest nur und berechnet selbst nichts.

![Der Reiter Statistiken](docs/screenshots/1.0.0/statistics.png)
*Produktion und Verbrauch eines Spielstands, hier aus der mitgelieferten Demo-Aufzeichnung.*

### Mit dem Spiel verbinden

Das Spiel kann seine Statistiken über eine *Pipe* an andere Programme senden. Das schaltest du einmal ein:

1. Füge den Startparameter `/pipe` hinzu.
   * **Ubisoft Connect:** *Spiele* → Anno 117 → *Eigenschaften* → *Startparameter* → *Hinzufügen* → `/pipe`.
   * **Steam:** in Steam eintragen (*Bibliothek* → Rechtsklick auf Anno 117 → *Eigenschaften* → *Allgemein* → *Startoptionen*) **und** wie oben in Ubisoft Connect, denn die Steam-Version startet darüber.
2. Starte das Spiel und den Planer, in beliebiger Reihenfolge.
3. Lade einen Spielstand. Der Reiter verbindet sich von selbst und zeigt **Verbunden**.

**Quelle** (oben rechts) wählt die Daten:

| Quelle | Verwendung |
|---|---|
| **Automatisch** | Die Pipe des Spiels. Läuft der [anno117-game-connector](https://github.com/anno-mods/anno117-game-connector), stattdessen dessen Daten, denn die Pipe kann immer nur ein Programm lesen. |
| **Spiel-Pipe** / **Game-Connector-App** | Nur diese Quelle. Die Pipe funktioniert nur unter Windows. |
| **Aufzeichnung (Demo)** | Spielt eine Aufzeichnung aus **Aufzeichnung laden …** ab, damit du die Ansicht ohne Spiel ausprobieren kannst, auch unter Linux. |

Klappt die Verbindung nicht, nennt der Status den Grund. Fahre für Details mit der Maus darüber:

| Status | Bedeutung und Abhilfe |
|---|---|
| **Warte auf das Spiel …** | Das Spiel läuft nicht, es ist kein Spielstand geladen, oder `/pipe` kommt nicht im Spiel an. Prüfe bei Steam beide Stellen. |
| **Spiel-Pipe belegt** | Ein anderes Programm liest die Pipe, etwa der Connector oder ein zweiter Planer. Schließe es, oder behalte den Connector und nutze *Automatisch*. |
| **Kein Zugriff auf die Spiel-Pipe** | Spiel und Planer laufen mit unterschiedlichen Rechten, zum Beispiel eines als Administrator. Starte beide gleich. |

### Die Ansicht lesen

* **Deine Inseln:** Klicke eine an, um sie anzuzeigen. Umschalt+Klick nimmt weitere dazu, ein Klick auf eine Region fasst ihre Inseln zusammen, und **Alle Inseln** ganz oben summiert alle Regionen.
* **Warenliste:** Filterknöpfe wählen eine Gruppe, das Suchfeld findet eine Ware. Jede Zeile zeigt Balken für Produktion und Verbrauch, die Bilanz (Δ t/min), Produktivität und Einkommen sowie die Produktion bei 100 % Produktivität.
* **Detailbereich** der gewählten Ware:
  * **Produktion über Zeit:** ein Diagramm. Verbrauch, Produktion und Produktion bei 100 % lassen sich ein- und ausschalten.
  * **Gebäude:** jeder Gebäudetyp mit Anzahl, Arbeitskraft und Produktivität. Das Spiel meldet die Arbeitskraft je Ware, daher teilt die App sie nach dem Bedarf jedes Gebäudes auf.
* **Handelsrouten** (Reiter oben): deine Handelsrouten, wie das Spiel sie über Pipe-Protokoll 3 sendet: Probleme, Schiffe, verlorene Schiffe, Stationen mit ihren Waren. Eine Station an der Insel eines Händlers, Statthalters oder Rivalen zeigt ihren Besitzer mit Porträt und die Session; die Baustelle der Pyramide heißt wie im Spiel **Pyramidendock**. Die Probleme sind die Zahlen der Fehler und Warnungen, die das Spiel selbst meldet: Welche es sind, sendet das Spiel nicht. Zeiten, Ladung und Karten deiner Routen zeigt [Im Spiel](#6-im-spiel) auf der Seite Handelsrouten.

### Item-Angebote

Was die Händler gerade anbieten, wie das Spiel es über Pipe-Protokoll 3 sendet (Reiter **Item-Angebote** oben).

* **Ein Reiter je Region** (Latium, Albion, Aegyptus) nennt die Zahl der angebotenen Items und hinter einem ★, wie viele davon du markiert hast. Die Händler der Region stehen nebeneinander mit Porträt und ihren Items, nach Seltenheit sortiert und in ihrer Farbe, sodass ein ganzes Sortiment ohne Scrollen passt.
* **Klicke ein Item an**, um es rechts wie im [Item-Inspektor](#item-inspektor) zu sehen: Effekte, Verstärkung, Preis und Quellen.
* **Markiere ein Item** mit dem ☆ in seinem Kopf, hier oder im Item-Inspektor. Bietet ein Händler ein markiertes Item neu an (es kam mit einer Auffüllung oder ist nach einem Verkauf zurück), erscheint ein Hinweis über den Reitern, egal welcher Reiter offen ist, und das Item ist in der Liste seines Händlers als **neu** markiert. **Zeigen** öffnet es hier. Mit **Windows-Benachrichtigung** (Standard) zeigt auch Windows den Hinweis; ein Klick darauf tut dasselbe, und die Taskleisten-Schaltfläche blinkt. Ohne Haken bei **Hinweise** gibt es gar keine, weder im Planer noch von Windows; neue Items sind in der Liste trotzdem markiert.
* **Beim Verbinden oder Laden eines Spielstands** kann der Planer nicht wissen, was vorher neu war: Die erste Liste jedes Händlers gibt einen Hinweis für die markierten Items **im Angebot**, nicht einen je Item.
* **Wann sich die Liste ändert:** Das Spiel sendet die Angebote in seinem eigenen Abstand, einige Minuten auseinander; eine Auffüllung oder ein Neuauswürfeln im Spiel braucht also eine Weile, bis es hier erscheint. Ein Item, das beim selben Händler innerhalb von 10 Minuten verschwindet und wiederkommt, wird nur einmal gemeldet, Neuauswürfeln wiederholt also keinen Hinweis.
* Die Hinweise brauchen den laufenden, verbundenen Planer, während du spielst. Das Spiel sendet, welcher Händler welches Item anbietet, aber keine Preise oder Mengen. Läuft das Spiel im Vollbild, hält Windows seine Benachrichtigungen womöglich zurück; verlass dich dann auf den Hinweis im Planer.
* **Keine Windows-Benachrichtigung?** **Testen** neben *Windows-Benachrichtigung* sendet sofort eine. Erscheint der Hinweis über den Reitern, aber Windows zeigt nichts, prüfe *Einstellungen → System → Benachrichtigungen*: Benachrichtigungen an, *Anno 117 Planner* erlaubt (es erscheint nach seiner ersten Benachrichtigung in der Liste), und unter *„Nicht stören“ automatisch aktivieren* die Regeln *Beim Spielen eines Spiels* und *Bei Verwendung einer App im Vollbildmodus* aus, denn sie greifen, während Anno läuft, auch wenn *Nicht stören* aus ist.

### Mit deinem Plan vergleichen

Hake **An Rechner senden** an. Der Rechner bekommt dann die Ansicht [Im Spiel (Pipe)](#die-ansichten). Sonst ändert sich nichts.

---

## Rechner

Das Herz der App. Du planst Inseln in allen drei Regionen, und sie berechnet, was daraus folgt.

![Der Reiter Rechner](docs/screenshots/1.0.0/calculator.png)
*Eine Insel im Rechner: Bewohner, Bilanz und woher jede Ware kommt.*

### Inseln

Die Liste links enthält deine Inseln nach Region, mit ihren Bewohnern. **Alle Inseln** oben fasst das Reich zusammen; was du je Insel einstellst, etwa Gebaut oder Inseleffekte, gibt es nur bei einer einzelnen Insel.

* **+ Insel hinzufügen:** Name, Region und die Fruchtbarkeiten der Insel.
* Doppelklick zum Umbenennen. Der Knopf **…** bietet **Fruchtbarkeiten**, **Umbenennen**, **Duplizieren** und **Löschen**.
* **Fruchtbarkeiten:** hake an, was die Insel hat. Ein Gebäude, dessen Fruchtbarkeit fehlt, produziert nur, wenn eine Entdeckung oder ein Gegenstand sie gewährt, und dann mit diesem Anteil seiner Produktivität. Sonst wird seine Ware importiert.

### Inseleffekte

Der Knopf oben rechts öffnet die Einstellungen der gewählten Insel:

* **Schutzpatron und Hingabe:** lokale Effekte wachsen mit dem höchsten erreichten Hingabe-Meilenstein. Erreicht die Hingabe aller Inseln, die die Gottheit verehren, zusammen die Hingabe des Wunders, wirkt es auf allen Inseln, was auch Module wie Silos freischaltet. Die Hingabe steigt mit der Zeit bis zum Glauben der Insel (Spieltext): der Dialog zeigt den Glauben der Insel, wie der Plan ihn berechnet, rahmt die Meilensteine, die er erreicht, grün ein und nennt ihre Effekte; **= Glaube der Insel** übernimmt ihn als Hingabe.
* **Inselgröße** (Latium mit Vulkan): wie viel das Vorkommen nach jedem Ausbruch enthält.
* **Feste:** hake die laufenden an.
* **Pracht:** der Rang von Amphitheater und Hippodrom und der Anteil der Gebäude in ihrer Reichweite.

### Baumaterialien

Bewohner brauchen weder Holz noch Beton, also lässt ein normaler Plan sie weg. Um sie aufzunehmen, hakst du oben rechts **Baumaterialien** an und trägst unter **Mengen festlegen …** ein, wie viele **Endgebäude** du je Material möchtest.

* Der Dialog zeigt die resultierenden t/min. Er nutzt die Produktivität, die für dieses Endgebäude eingestellt ist.
* Vorketten kommen mit ihren eigenen Produktivitäten dazu und erscheinen in den normalen Ansichten, unter **Verwendet von** als *Baumaterialien* markiert.
* Die Menge kommt zu dem hinzu, was sonst noch diese Ware braucht. Beim Abhaken bleiben deine Zahlen für später erhalten.
* Sie erreicht auch den Vergleich **Im Spiel (Pipe)**.

### Bewohner und Attribute

Jede Bewohnerstufe hat eine Kachel. Trage die Zahl der Wohnhäuser ein, und die Kachel zeigt Bewohner und Arbeitskraft. Drei Knöpfe sitzen darauf:

* **Bedürfnisse:** Hake ein Bedürfnis ab, um es nicht mehr zu versorgen. Seine Bewohner und Attribute verschwinden mit. **In Reichweite** legt je öffentlichem Gebäude den Anteil der Wohnhäuser dieser Stufe in seiner Reichweite fest: Wohnhäuser außerhalb bekommen weder sein Bedürfnis noch dessen Bewohner. Produktionsgebäude haben einen eigenen (Reiter Flächeneffekte in ihrem Boni-Dialog). Eine eigene Kategorie zeigt öffentliche Gebäude, die die Stufe nicht braucht, die sie aber trotzdem erreichen, etwa einen Tempel für Liberti. Sie beginnen bei 100 %, wenn eine andere Stufe der Insel sie braucht, sonst bei 0 %. Amphitheater und Hippodrom erreichen die ganze Insel.
* **Flächeneffekte & Spezialisten:** hake an, was die Wohnhäuser dieser Stufe erreicht (Schreine, Epikur des Wassers, Breistände mit Thermopolien, Effekte von Gottheiten), und setze den Anteil in Reichweite. Effekte aus Forschung, Festen oder von Gottheiten stehen unter ihrem Namen. **Nur auf dieser Insel verfügbare Effekte** blendet den Rest aus.
* **Items:** die Items der Insel in der Villa des Praetors (Radius 36) und den Officia (Radius 24) und ihre heroischen Effekte, jedes als Karte wie im Item-Inspektor (Haken vor dem Symbol, Boost mit der Bedingung, die das Spiel prüft). Bei einem Villa-Item legst du fest, wo es sitzt und welcher Anteil der Wohnhäuser jeder Stufe in seinem Radius liegt; Items ohne eigenen Wert nutzen den Anteil oben. Ein Spielstand-Import trägt beides ein. Der Knopf zählt die Items, die diese Stufe erreichen.

Das **Feld rechts** zeigt:

* die Attribute der Insel und den Stadtstatus mit dem Fortschritt zum nächsten,
* **Einkommen**, **Unterhalt**, **Passiver Handel** (falls du welchen gesendet hast) und die **Bilanz**,
* **Romanisierung** (Albion, Aegyptus): der Wert, den das Spiel anzeigt. Ohne ihn schätzt die App einen aus deinen Bewohnern und deinem Schutzpatron. Er mischt die Werte des Stadtstatus.

**Darunter** zeigt ein Balken die Bevölkerung, die benötigte gegen die verfügbare Arbeitskraft je Art und die Importe.

### Die Ansichten

| Ansicht | Was du siehst |
|---|---|
| **Bedürfnisse** | Jedes Bedürfnis mit Verbrauch, Herkunft, gewonnenen Attributen und Abnehmern. Klappe eine Zeile für ihre Kette auf. Hake eine Zeile ab, um die Ware nicht mehr zu liefern. **Kacheln** schaltet auf ein Raster um; klicke eine Kachel für ihre Abnehmer und Kette an. |
| **Produktionsgebäude** | Jede hier hergestellte Ware mit ihren Gebäuden. Hier triffst du die Entscheidungen, siehe unten. |
| **Importe** | Waren von anderen Inseln oder Händlern. Dazu kommt, was passiver Handel bringt (grün) und was diese Insel exportiert. |
| **Handelsrouten** | Der Routenplaner, siehe [Handelsrouten](#handelsrouten). |
| **Im Spiel (Pipe)** | Nur mit eingeschaltetem *An Rechner senden*. Je Ware: geplante gegen gebaute Gebäude, Fortschritt, was fehlt, geplante gegen produzierte t/min und Produktivität. Verknüpfe jede Planinsel mit einer Spielinsel. Inseln aus einem Spielstand oder einer Austauschdatei sind über die Inselkennung des Spiels verknüpft, andere über den gleichen Namen. |

### Produktionsgebäude

* **Gebäude:** wie viele du brauchst. **Gebäude aufrunden** schaltet auf ganze Gebäude um.
* **Gebaut / Fehlend:** trage ein, was du hast, und die Differenz erscheint als fehlend (+) oder als über Bedarf gebaut (−). Die Ansichten **Bedürfnisse** und **Alle Gebäude** haben beide diese Spalten, und auch die Kacheln zeigen die Differenz. Die gebaute Zahl gilt je Gebäudetyp für die ganze Insel.
* **Produktion:** woher die Ware kommt:
  * selbst hergestellt. Stellen mehrere Gebäudetypen die Ware her, beginnt der Planer mit dem, der auf dieser Insel pro Gebäude am meisten herstellt (mit seiner Produktivität), unter denen, die die Insel bauen kann; du kannst einen anderen wählen,
  * **Import von** *einer anderen Insel* (der Lieferant produziert dann mehr, und eine Route erscheint),
  * **Import aus dem Hafen** *eines Statthalters*, sobald du diesen Hafen auf der Werkstatt-Seite Handel hinzugefügt hast. Er liefert höchstens, was der Statthalter produziert, und der Name nennt diese Rate. Eine Route erscheint, und der restliche Bedarf gilt als von Händlern gekauft,
  * **Von mehreren Inseln importieren…**, um aufzuteilen, auch auf Häfen von Statthaltern. Die Lieferanten liefern in der angezeigten Reihenfolge (▲ / ▼ ändern sie), jeder mit festen t/min, **bis zu seinem Überschuss** (was seine gebauten Gebäude über den eigenen Bedarf und die zuerst belieferten Inseln hinaus herstellen; ein Statthalter bis zu dem, was er produziert) oder **den Rest**,
  * **Import (Handel)** von Händlern, der keine Gebäude hinzufügt,
  * **Feste Anzahl Gebäude…** legt je Typ eine Anzahl Gebäude fest, die mit voller Leistung laufen, zum Beispiel 9 Goldwäscher neben deinen Goldminen. Sie liefern zuerst; den Rest deckt der oben gewählte Typ oder die Lieferanten. So stellst du einen Teil einer Ware auf der Insel her und importierst den Rest. Die Spalte Gebäude zeigt sie als „+ 9 fest“, der Tooltip, was jeder Typ herstellt, und einen Überschuss.
* **t/min:** der Bedarf. Grün heißt, dass passiver Handel einen Teil deckt; der Tooltip nennt Tonnen und Münzen.
* **Produktivität:** öffnet den Dialog für dieses Gebäude auf dieser Insel:
  * Items, normal oder verstärkt, und ihr heroischer Effekt,
  * Aquädukt oder Bewässerung,
  * Module wie Silos oder Taubenschläge, die erst wirken, wenn das Wunder der Gottheit in deinem Plan existiert,
  * Gebäude in Reichweite, etwa die Kornspeicher von Aegyptus,
  * zusätzliche Produktivität von Hand.

  Entdeckungen, Schutzpatron, Feste, Vulkan und Jahreszeiten wirken automatisch und stehen dort aufgelistet.

  Der Reiter **Bewohner**: Auch in Produktionsgebäuden wohnen Menschen, wenn öffentliche Gebäude oder Flächeneffekte sie erreichen (Markt +1, Tempel +2, ein Schrein, die Forschung der Breiküche mit +1 um sie herum; eine Haferfarm bekommt Liberti). Hake an, in wessen Reichweite dieser Gebäudetyp steht, und stelle den Anteil seiner Gebäude in dieser Reichweite ein, wie bei den Flächeneffekten einer Stufe. Standardmäßig ist nichts angehakt, denn die meisten Farmen und Werkstätten stehen außerhalb der Stadt. Nach einem Spielstand-Import nutzt der Plan stattdessen die Menschen, die das Spiel in jedem Gebäude gezählt hat.
* **Arbeitskraft:** die eigene, oder die der ganzen Kette, wenn zugeklappt.
* **Verwendet von:** welche Bedürfnisse, Gebäude oder Inseln die Ware abnehmen.

Der Bedarf wird in dieser Reihenfolge gedeckt: Nebenprodukte anderer Gebäude, dann passiver Handel und erst dann eigene Gebäude oder Importe. **Vorkommen** wie Obsidian werden mit dem verglichen, was der Ausbruchszyklus liefert; fehlt etwas, weist die App auf den Import hin.

---

## Handelsrouten

Rechner → **Handelsrouten**. Wenn eine Planinsel oder der Hafen eines Statthalters eine Insel beliefert, berechnet das Fahrzeiten, Schiffe, Tonnen je Fahrt, Hafenlast und Flottenkosten. Es gibt vier Seiten. Die Ergebnisse der Route wirken nicht auf Produktion oder Bilanz zurück: Dieser Planer sagt dir, was deine Importe erfordern.

### 1. Die Route anlegen

Wähle in der Spalte **Produktion** der empfangenden Insel **Import von** *dem Lieferanten*: einer anderen Insel oder dem Hafen eines Statthalters. Ohne das steht auf der Seite, dass keine Handelsrouten nötig sind.

### 2. Inselpositionen

Wähle deine **Kartenvorlage**, die **Größe** und ob du mit **Verheißung des Vulkans** spielst (größeres Latium mit Cinis). Wähle eine Region, links eine Insel und klicke ihren Platz an. Hinzugefügte Häfen von Statthaltern stehen ebenfalls in der Liste; setze sie dorthin, wo die Insel des Statthalters in deinem Spiel liegt. Dasselbe gilt für die Inseln von Statthaltern und Händlern, die ein Spielstand-Import gefunden hat. Die Inseln der Händler und Plünderer sind eigene Plätze (gestrichelt, *Händler 1*, *Plünderer 1*): Dort stehen nur Häfen, und ein Spielstand-Import setzt die Insel eines Händlers oder Piraten auf ihren Platz. In Aegyptus erreicht ein Schiff sie über das Wasser rund um die Insel. Aegyptus hat eine feste Karte. **Kampagne** ist die Karte der Kampagne für Latium und Albion: Die festen Inseln heißen nach ihrer Datei (Player 01, Large 01), die zufälligen Plätze sind nummeriert; die Größe spielt dort keine Rolle. Nach dem Import eines Spielstands stehen die Inseln schon an ihrem Platz, auch auf einer Zufallskarte. Routen mit Inseln ohne Position stehen mit einer Warnung in der Liste. **Große Karte…** öffnet die Liste und die Karte in einem Fenster, das fast so groß wie dein Bildschirm ist.

![Inselpositionen](docs/screenshots/1.0.0/calculator_positions.png)
*Inseln und der Hafen eines Statthalters auf der Latium-Karte, mit ihrer Route.*

### 3. Flotte

Eine **Schiffsvorlage** ist ein Schiff mit Modulen und einem Kapitän. Die Kapitäne stehen von A bis Z als Karten mit ihren Effekten da, wie im Item-Inspektor: Der Haken vor dem Symbol wählt einen, und *Boost erfüllt* sagt, ob die Bedingung des Kapitäns in deinem Spiel erfüllt ist.

**Schiffswerte** vergleicht deine Vorlage mit dem nackten Schiff oder, unter **Vergleichen mit** gewählt, mit der Vorlage wie gespeichert oder einer anderen Vorlage der Flotte: Geschwindigkeit je Windrichtung, voll beladen und auf dem Nil, Fracht, Beladen, Überfahrtszeiten, Unterhalt und Baukosten. Die **Windrose** zeigt, wo Wind hilft oder bremst, und für Aegyptus kommt eine für die Flussströmung hinzu. **Vergleichen …** neben den Knöpfen der Flotte stellt zwei beliebige Vorlagen nebeneinander. Fahre über einen Wert für seine Rechnung: Eine Transferzeit etwa hängt von Geschwindigkeits- und Transferboni zusammen ab, ein Kapitän mit +15 % Geschwindigkeit und +15 % Transfer ist zwischen den Provinzen also so schnell wie einer mit +30 % Transfer.

**Effekte auf alle Schiffe** listet, was dein Plan jedem Schiff gibt. Effekte aus Entscheidungen oder Quests lassen sich dort einschalten, weil der Plan sie nicht kennen kann.

### 4. Häfen

Setze für jede Insel die Stufe des **Kontors**, die **Handelspiers** und **Items**. **Routen hier** gegen **Kapazität der Insel** zeigt die Verlade-Last; Rot heißt überlastet.

### 5. Routen

Jede Route nennt ihre Waren, t/min, Entfernung, Überfahrtszeit und einfache Fahrzeit.

![Handelsrouten](docs/screenshots/1.0.0/calculator_routes.png)
*Eine Route von Tarragons Hafen nach Roma, mit Waren, Zeiten, Schiff und Ladung.*

* **Schiff:** wähle eine Vorlage.
* **Rundfahrt:** zeigt die berechnete Zeit, und der Tooltip teilt sie in beladen, leer und Umschlag auf. **Trage die Zeit zwischen Handelsvorgängen aus dem Statistikbildschirm des Spiels ein**, um sie zu ersetzen. Schiffe und Tonnen je Fahrt rechnen sich daraus neu. Trage sie als Rundfahrt eines Schiffs ein; 0 kehrt zur berechneten Zeit zurück.
* **Schiffe:** *auto* nutzt die vorgeschlagene Zahl. Bei weniger wird die Ladung rot und warnt dich.
* **Umweg:** gesegelte Strecke in % der Luftlinie. Erhöhe ihn, wenn der Hafen weit um die Insel herum liegt. Der Standardwert steht oben auf der Seite. Sobald du eine Rundfahrt einträgst, wirkt er nicht mehr.
* **Kanäle** (Aegyptus): Der schnellste Kanal zwischen den Inseln hindurch wird gewählt; wähle einen anderen, wenn du beobachtest, dass deine Schiffe ihn statt dem berechneten nehmen.
* **Inselhopping…:** Waren für eine Insel kommen über eine Drehscheiben-Insel, die andere Inseln beliefern (A bekommt Brot von B, C und D liefern es an B). Hake die Waren an und wähle je Ware, woher die Drehscheibe sie bekommt. Die Bewohner der Drehscheibe nutzen die ausgeladenen Waren mit, also tragen ihre eigenen Lieferungen beides. Waren, die eine Route nur weitergibt, zeigen ↪, und der Tooltip nennt ihre Herkunft. Ketten jeder Länge zählen; ein Kreis (A von B, B von A) wird bei Händlern gekauft.

**Kosten der Handelsflotte** summiert Schiffe, Unterhalt, Arbeitskraft und Baukosten je Vorlage.

### 6. Im Spiel

Nach dem Übernehmen eines Spielstands schaltet **Geplant | Im Spiel** oben auf der Seite Routen zu deinen Routen, wie das Spiel sie hat, nur zum Ansehen: alle Routen in einer Liste, egal welche Insel der Rechner zeigt. Die Liste nennt Name, Halte, Schiffe und Rundfahrt jeder Route; sortiere nach jeder Spalte, der Filter findet Routen nach Name, Insel oder Ware. Die gewählte Route zeigt:

* ihre Halte in Reihenfolge mit der Fahrzeit jeder Teilstrecke, und je Halt die Ladeslots, die er lädt und entlädt (Ware und Menge, 1 bis 50 t; Geisterware markiert), die Ladezeit und die Tonnen an Bord, wenn das Schiff ablegt;
* die Schiffe (Typ, Module, Vorlage der Flotte), ihre Slots und Ladung und ihren Unterhalt;
* die **Rundfahrt** der ganzen Route, aus der Karte berechnet wie bei den geplanten Routen: jede Teilstrecke mit dem Schiff der Route, Wind, Flussströmung, Überfahrt zwischen den Provinzen und der Ladung an Bord, dazu Laden und Entladen an jedem Halt. Die Ladung folgt den Slots: Ein Ladehalt füllt einen Slot bis zu seiner Menge, ein Entladehalt nimmt seine Menge heraus. Bei Schiffen verschiedener Typen zählt das langsamste;
* den Rundkurs auf der Karte, die Halte nummeriert: eine Karte je Provinz, in der die Route hält, die Teilstrecken aus einer Provinz hinaus bis zu ihrem Rand gezeichnet, und zwischen zwei Karten ein Pfeil je Teilstrecke mit Überfahrtszeit und ganzer Teilstrecke. Auf einem breiten Bildschirm (Vollbild auf WQHD) stehen die Karten neben der Route, sonst darunter. Das **Mausrad** zoomt eine Karte am Mauszeiger, **Ziehen** verschiebt sie, ein **Doppelklick** zeigt sie ganz (auch auf der Seite Inselpositionen).

Das nächste Übernehmen frischt die Ansicht auf. Fehlen Kartenpositionen von Halten, zeigt die Rundfahrt *?*.

**Berechnet | Aufgezeichnet** oben rechts schaltet auf die Zeiten der letzten vollständigen Runde, die der Spielstand aufgezeichnet hat: die Rundfahrt und die Zeit vom Handel an einer deiner Inseln bis zum Handel an deiner nächsten, Laden inbegriffen. Das Spiel zeichnet einen Besuch nur an deinen eigenen Inseln auf, nur wenn ein Schiff dort handelt, und nicht, welches Schiff es war, darum:

* ein Halt anderer (ein Statthalter, ein Händler) zeichnet nichts auf; seine Zeit steckt in der Teilstrecke davor;
* bei mehreren Schiffen eines Typs auf einer Route ist nur die Rundfahrt bekannt, nicht die Teilstrecken;
* nur die letzte Runde zählt, da Routen sich oft ändern. Eine Route ohne vollständige Runde in den Besuchen des Spielstands (kurz vor dem Speichern geändert, ein Halt ohne Handel) zeigt *–* und nennt den Grund.

---

## Werkstatt

Werkzeuge zum Ausprobieren. Nur **Handel** und der **Forschungsplaner** können deinen Plan ändern, und beide teilen das auch mit.

### Produktionsketten

Wähle eine Ware, um ihre Kette als Diagramm mit Gebäuden je Schritt zu sehen.

![Produktionsketten](docs/screenshots/1.0.0/hub_chains.png)
*Eine Produktionskette mit perfektem Verhältnis und Kachelbedarf.*

* Klicke die Produktivität eines Schritts an, um sie nur hier zu ändern. **Boni zurücksetzen** nimmt das zurück.
* **Boni:** rechne mit keinen (Spielwerte), den Entdeckungen und dem Schutzpatron deines Plans, den Favoriten des Gebäude-Sandkastens oder allem auf einer deiner Inseln.
* **Perfektes Verhältnis** findet die kleinste Zahl an Endgebäuden, bei der jeder Schritt fast voll ausgelastet ist.
* **Gebäude eines Schritts** legt einen Schritt fest und passt die anderen an.
* **Versorgung** darunter zeigt, wie viele Wohnhäuser je Stufe ein Gebäude oder die ganze Kette versorgt, ihre Kacheln und wie viele Wohnhäuser stattdessen auf diese Kacheln passen würden.

### Gebäude-Sandkasten

Vergleiche **Item-Setups** nebeneinander, für **Produktionsgebäude** und **Wohnhäuser**.

* Wähle links ein Gebäude, eine Kette oder eine Stufe. Füge mit **+ Setup** Setups hinzu und fülle ihre Plätze. Die Platzzahl folgt dem Spiel: Officium, Villa und Sockel aus Entdeckungen und Prestige.
* **Vorschläge** füllt Setups mit den besten Itemsn für höchste Leistung oder geringsten Unterhalt.
* Markiere je Gebäude eine Bestückung als **Favorit**, damit Ketten und Kacheln pro Ware sie nutzen können. Im Rechner bietet der Boost-Dialog eines Produktionsgebäudes seine gespeicherten Bestückungen unter **Werkstatt-Ausstattungen** an, den Favoriten zuerst; eine Auswahl hakt ihre Items, Aquädukt, Modul und Gebäude in Reichweite an.
* Der Sandkasten hat eigene Schutzpatrone, Wunder, Vulkan, Jahreszeiten und Stadtstatus. **Entdeckungen und Reichseffekte meines Plans** bezieht diese mit ein. Die Schwierigkeit kommt immer aus dem Plan.
* Wohnhaus-Karten haben dieselben Dialoge *Bedürfnisse* und *In Reichweite von* wie der Rechner, und jeder Wert hat einen Tooltip mit seinen Quellen.

### Kacheln pro Ware

**Waren:** Wie effizient nutzt die Produktion jeder Ware das Land? Je Ware und Stufe:

* gewonnene Bewohner und Wohnhäuser je t/min,
* Kacheln je t/min der ganzen Kette (Gebäude, Felder, Freiflächen, Lagerhaus-Anteil und Straßen),
* Bewohner je Kachel, Arbeitskraft und Einkommen je t/min,
* **Nettogewinn:** die Bewohner, die das Bedürfnis je t/min bringt, minus die Bewohner, die Häuser stattdessen auf den Kacheln der Kette fassen würden. Grün: Die Kette ist ihren Platz wert.
* **Wohnhäuser bis Gewinn:** wie viele Wohnhäuser die Kette, aus ganzen Gebäuden gebaut, versorgen muss, bis sie mehr Bewohner bringt als diese Häuser. „Nie“, wo sie es je t/min nicht tut, egal wie groß die Kette ist.
* **Ausgewogene Kette:** der Nettogewinn der kleinsten Kette, die du wirklich bauen würdest: ganze Gebäude mit mindestens 90 % ihres Landes genutzt (nach Kacheln gewichtet, da eine halb leere Farm mehr verschwendet als eine halb leere Werkstatt; bis 40 Endgebäude, sonst die am besten genutzte Größe). Der Tooltip zeigt ihre Gebäude je Region, die versorgten Wohnhäuser und ihre Kacheln. Das Vergleichsfenster zeigt sie auch für jede Variante.
* **Bestmöglich:** der Nettogewinn pro t/min mit jedem Bonus, den das Spiel einem Gebäude bietet, auch als **Boni: Bestmöglich** wählbar: alle Entdeckungen, alle Schutzpatron-Monumente (Thoths Bibliothekseffekt, die Module, die die Monumente freischalten), Amphitheater und Hippodrom auf Prachtstufe X (der Bonus der Pferdezüchter in Latium), für jedes Gebäude sein bester Schutzpatron mit voller Hingabe, Aquädukt, Modul, alle Speicher in Reichweite (Aegyptus; seit Spielversion 3.0.1 zählt nur der größte) und die beste Item-Bestückung für eine Villa mit den meisten Item-Plätzen. Der Tooltip zeigt die Ausstattung jedes Gebäudes.
* **Items in Reichweite…:** Hake die Items an, die Bewohner bringen und die du wirklich neben deine Wohnhäuser stellst (die meisten sind einzigartig oder heroisch: eins pro Spiel, oft mit kleinem Radius), ob ihr Boost erfüllt ist und ob ihr heroischer Effekt aktiv ist (Gabrias: +2 Bewohner mit Lyren, solange er aktiv ist). Jedes Item zeigt seine Effekte wie im Item-Inspektor. Bei Bestmöglich erhöhen angehakte Items für eine Ware den Gewinn der Kette (Bäckerin Augcrusta: +2 für Brot), angehakte Items für jedes Wohnhaus in Reichweite die Häuser stattdessen (Acerbas +1, Decimus +10 % / +15 %). Mit den Favoriten des Produktions-Sandkastens zählen die Items der Favoriten-Bestückung jeder Stufe. Ein ✦ markiert Waren, deren Bedürfnis ein Item ohne die Ware erfüllt (genannt, nicht eingerechnet).
* **Tooltips** zeigen Schritt für Schritt, wie jeder Wert entsteht. Beim Überfahren der nächsten Zelle erscheint ihr Tooltip sofort; ein Klick auf einen Wert hält seinen Tooltip fest (scrollbar, Text markierbar), bis du woanders klickst. Doppelklick auf eine Ware vergleicht die Regionen, auf eine Stufe öffnet ihre Häuser stattdessen.

**Ist eine Kette ihren Platz wert?** Die beiden letzten Spalten vergleichen sie mit Wohnraum auf derselben Fläche:

* **Häuser stattdessen…** legt je Region fest, was die Kacheln einer Kette fassen würden: eine Stufe und die Bedürfnisse, die ihre Häuser bekommen, angehakt im selben Dialog wie bei den Wohnhäusern des Gebäude-Sandkastens. Standardmäßig nur öffentliche Gebäude und Monumente; Bezug ist so die Stufe mit den meisten Bewohnern je Kachel: Patrizier in Latium, Edelmänner in Albion, Priester in Aegyptus. Die unter **Öffentliche Gebäude** gesetzten Prachtstufen von Amphitheater und Hippodrom zählen mit. Doppelklick auf eine Stufe in der Tabelle ändert ihre Region.
* Die Kacheln jedes Gebäudes kosten die Bewohner, die Häuser **in der Region fassen würden, in der es steht**. Minen, Steinbrüche und Flussgebäude stehen auf festen Plätzen, Hafengebäude (Austernfarm, Sardinenhütte, Salzgärten, …) an der Küste oder im Wasser und Gebäude in Aegyptus' Flussaue: Sie kosten keine. Albions Moor zählt, denn trockengelegt trägt es Häuser.
* **Gebäudetypen:** Wo mehrere Gebäudetypen eine Ware herstellen (Kohlemine oder Köhler, Goldmine oder Goldwäscher), nimmt jede Kette den, dessen Kacheln die wenigsten Bewohner kosten, einschließlich des Brennstoffs der Gebäude, die Kohle verbrennen.
* **Ketten gebaut:** *in der Region der Stufe* (was dort nicht herstellbar ist, wird importiert und nicht gezählt) oder *wo ihre Kacheln die wenigsten Bewohner kosten*: Jeder Schritt, auch das Endgebäude, steht in der Region, in der sein Land am wenigsten wert ist, mit den Boni dieser Region. Seife entsteht dann in Aegyptus, ihr Schmalz von den Wildgansjägern in der Flussaue.
* **Items, die Rohstoffe tauschen:** Mit dieser Option darf ein Gebäude ein Item nutzen, das einen seiner Rohstoffe gegen eine andere Ware tauscht (Tiranna: Tyrischer Purpur → Farbstoffe im Webstuhl), wo das Bewohner spart. Nur der Tausch zählt, nicht die übrigen Effekte des Items; in der Region der Stufe nimmt die Kette dann die Produzenten, deren Kacheln die wenigsten Bewohner kosten.
* **Doppelklick auf eine Ware** vergleicht ihre Kette in der Region der Stufe mit ihrem Endgebäude in jeder Region (die Rohstoffe dort, wo sie die wenigsten Bewohner kosten): Kacheln je Region, verlorene Bewohner, Nettogewinn, Gewinnschwelle und die Gebäude mit ihren Regionen.
* Transport zwischen Regionen, die Arbeitskraft der Kette und die öffentlichen Gebäude der zusätzlichen Häuser werden nicht gezählt.

Stelle **Straßen** und **Produktionsgebäude pro Lagerhaus** ein und wähle dieselben **Boni** wie oben. Mit **Favoriten des Produktions-Sandkastens** nutzt jedes Gebäude seine Favoriten-Bestückung in jeder Region.

**Öffentliche Gebäude:** Ist ein Gebäude seine Fläche wert? Für jedes öffentliche Gebäude, jeden Prachtbau, jeden Schrein, jedes Produktionsgebäude mit Bewohnerbonus und jedes Gebäude, das einen durch ein eingesetztes Item erhält (Iphitus von Iolia für die Schneider; in einem öffentlichen Gebäude oder Schrein reicht ein Item wie das Gebäude entlang der Straßen), in dieser Reihenfolge gruppiert, berechnet die Seite in einem idealen Blocklayout:

* die Reichweite und die erreichten Wohnhäuser,
* hinzugefügte Bewohner, Bewohner je Kachel,
* **Häuser stattdessen** (Bewohner, wenn dieselbe Fläche Wohnraum wäre), **Nettogewinn** und den Break-even.

Diese Einstellungen ändern das Ergebnis:

* **Wohnhäuser pro Blockreihe** legt das Layout fest.
* **Reichweitenbonus** fügt von Hand Prozent hinzu. **Reichweiten-Entdeckungen meines Plans anwenden** zählt deine Forschung dazu.
* **Straßen:** Feldwege oder gepflastert. Gepflastert vervielfacht die Straßenreichweite mit 1,5.
* **Amphitheater-Pracht** / **Hippodrom-Pracht:** Die Wirkungen des Rangs auf Wohnhäuser in Reichweite zählen für Bewohner und Attribute. Die Stufen unterscheiden sich: Patrizier zum Beispiel bekommen von den Rängen des Amphitheaters nur den Bonus für versorgte Wohnhäuser.

Produktionsgebäude bekommen einen Kreis, den nichts vergrößert. Gebäude auf einem festen Slot zeigen nur den Break-even. Gewährt nur eine Entdeckung den Effekt, sagt die Zeile das und verlinkt sie.

### Handel

Wähle links einen NPC-Händler, Piraten oder Statthalter. Die Piraten (Caeso in Latium, Voada in Albion, Kandis in Aegyptus) handeln wie die anderen Händler, sobald du ein **Handelsabkommen** mit ihnen hast; sie beginnen im Krieg, das Abkommen lässt sich im Frieden oder Verteidigungspakt erbitten. Mit ihnen hat jede Region drei Händler statt zwei. Die Felder oben setzen die **Spielphase** sowie den **Nachschub**, die **Budgets** und den **Vorrat** des passiven Handels im Plan. Diese drei ändern deinen Plan.

**Angebotene Waren** listet den Vorrat mit Nachschub, Lagergrenze und dem, was du sonst bauen müsstest: Gebäude, gesparte Kacheln und Wohnhäuser, die dort Platz hätten. Hake an, was du wirklich kaufen würdest. Bei Händlern wirkt das nur auf die Summe unter der Tabelle. Bei Statthaltern bestimmen die Haken auch, was **Angehakte Waren liefern an** schickt.

**Durch Quests freigeschaltet** listet Waren, die eine Quest unabhängig von der Phase hinzufügt, und **Öffnen** führt zu dieser Quest im Wiki. Sie sind als *aus einer Quest* markiert und zunächst nicht angehakt. Kaufst du eine davon, geht die App davon aus, dass du sie freigeschaltet hast.

**Bevorzugte Waren** und **Handelsbudget** zeigen bessere Preise und das Budget je Phase.

**Die Flotte des Händlers** bringt passiven Handel in deinen Plan:

1. **Waren wählen…** (oder Doppelklick auf eine Budgetzeile): die Tonnen, die ein Schiff bei einem Anlegen kauft, im Rahmen des Budgets je Schiff. Zu viel wird passend auf das Budget gekürzt.
2. Jedes Schiff fährt alle deine Inseln in den Regionen des Händlers nacheinander an, kehrt zum Händler zurück und beginnt von vorn. Eine Insel sieht also alle *Rundenzeit ÷ Schiffe* ein Schiff.
3. **Die Rundenzeit** ist aus einer gemessenen Runde geschätzt: 1 h 2 min 6 s über 23 Inseln, skaliert mit **Inseln in der Runde** (auto: die deines Plans) und **Umweg**.
4. **Zeit zwischen Besuchen:** Trage den Wert aus dem Statistikbildschirm des Spiels ein. Er ersetzt die Schätzung ganz und ist mit Abstand die bessere Zahl.
5. Jede Insel erhält *Tonnen je Anlegen ÷ Zeit zwischen Besuchen*, in t/min.
6. **Vorrat des passiven Handels:**
   * **Normal:** nur die Waren des Lagers. Ein Anlegen nimmt höchstens die Lagergrenze, alle Inseln zusammen höchstens den Nachschub. Betroffene Waren sind rot markiert.
   * **Unbegrenzt:** jede Ware, ohne diese Grenzen.
7. **An den Rechner senden:** Jede Planinsel in den Regionen des Händlers erhält das. Es deckt Bedarf vor Produktion und anderen Importen. Was die Insel verbraucht, geht zum Händlerpreis von ihrer Bilanz ab. Ab dann folgt der Eintrag dieser Seite und deiner Inselzahl. **Aus dem Rechner entfernen** nimmt ihn zurück.

**Beispiel:** Störe von Diana im Post-Game, Budget Extravagant, Vorrat Unbegrenzt, 23 Inseln. 2.000 Münzen je Anlegen bei 54 Münzen je Tonne kaufen 37 t. Mit 6 Schiffen kommt alle 10,35 Minuten eines an. Das sind 3,58 t/min je Insel oder 82 t/min insgesamt. Eine Insel, die alles nutzt, zahlt etwa 193 Münzen pro Minute.

**Statthalter** handeln auf zwei Wegen. Die Tabelle heißt **Was der Statthalter auf der Hauptinsel produziert**: t/min = Produzenten dieser Ware beim Statthalter × Ausstoß des Gebäudes bei 100 %, für die gewählte Spielphase und **Region**. **Region** bietet nur an, wo sie siedeln dürfen.

![Ein Statthalter auf der Seite Handel](docs/screenshots/1.0.0/hub_governor.png)
*Was Tarragon im Endspiel pro Minute produziert, die abzuholenden Waren sind angehakt.*

**1. Ihre Schiffe besuchen deine Häfen.** Das nutzt dasselbe Flottenmodell und **An den Rechner senden** wie bei Händlern, mit diesen Unterschieden:

* Ihre Flotte wächst mit der Spielphase. Die meisten Statthalter haben von früh bis spät 1, 1, 2, 3, 4 und 5 Schiffe. Licia Ma und Concordia haben 1, 2, 3, 5, 6 und 7.
* Sie verkaufen nur die angebotenen Waren, bis zu ihrer Produktion und ihrer Lagergrenze. Die Einstellung **Vorrat des passiven Handels** hebt diese Grenzen nicht auf.

**2. Du holst die Waren mit eigenen Schiffen in ihrem Haupthafen ab.** Das ist der größte Nutzen eines Statthalters, weil du seine ganze Produktion auf eine Insel bringen kannst:

1. Klicke unter **Im Hafen des Statthalters mit eigenen Schiffen kaufen** auf **Hafen des Statthalters hinzufügen**. Ein Statthalter produziert auf jeder seiner Inseln, und deine Routen können mehrere davon anlaufen: **Weiteren Hafen hinzufügen** fügt einen weiteren hinzu, und **Name und Mengen…** legt Name, Region und die Menge je Ware fest (die Mengen des Haupthafens folgen Spielphase und Region dieser Seite). Den Hafen, mit dem du arbeitest, wählst du in der Liste neben den Knöpfen.
2. Hake die Waren in der Tabelle an, wähle eine Insel und klicke **Angehakte Waren liefern an**. Oder wähle den Hafen in der Spalte **Produktion** des Rechners als Quelle einer Ware. In beiden Fällen produziert diese Insel die Ware nicht mehr selbst.
3. Setze den Hafen unter Rechner → Handelsrouten → **Inselpositionen**. Die Route erscheint dann unter **Routen** mit dem Statthalter als Start. Dort wählst du das Schiff und siehst die nötigen Schiffe.

Der Abschnitt zeigt, wie viel du von jeder Ware nutzt, etwa *Brot: 5 von 5 t/min genutzt*. Braucht eine Insel mehr, als der Hafen liefert, gilt der Rest als von Händlern gekauft. Im Hafen gekaufte Waren gehen zum Preis des Statthalters unter **Von NPCs gekauft** von der Bilanz der Insel ab. Lädt eine Route je Schiff mehr, als die Lagergrenze des Hafens erlaubt, wird sie rot. Der Hafen folgt der auf dieser Seite gewählten Spielphase und Region. **Diesen Hafen entfernen** nimmt auch seine Lieferungen zurück.

![Der Abschnitt zum Hafen des Statthalters](docs/screenshots/1.0.0/hub_governor_harbour.png)
*Der Hafen im Plan, die Nutzung jeder Ware und die Flotte des Statthalters.*

**Eine Insel diesem Statthalter überlassen?** vergleicht, was seine Lieferung dir spart, mit den Wohnhäusern, die die Insel bei eigener Nutzung fassen würde.

### Flotten-Testbereich

Probiere Schiffsvorlagen aus, ohne deine Routen anzufassen. **Flotte des Plans übernehmen** startet mit deinen aktuellen. Die Entdeckungen und Schutzpatrone deines Plans zählen weiterhin. Die Übersicht nennt je Vorlage Grundgeschwindigkeit, Geschwindigkeit mit Boni, voll beladen, Fracht, Wind- und Flussgeschwindigkeit, Transfergeschwindigkeit und die Zeit jedes Transfers zwischen den Provinzen; fahre über einen Wert für seine Rechnung.

### Forschungsplaner

Der ganze Entdeckungsbaum. Hier markierte Entdeckungen sind die aus den **Einstellungen**, sie wirken also im Rechner.

* **Klick:** eine Entdeckung mit dem günstigsten Weg dorthin einreihen. Nochmaliger Klick entfernt sie.
* **Strg+Klick:** erforscht oder nicht. **Umschalt+Klick:** 10 Stufen einer wiederholbaren Entdeckung. **Rechtsklick:** mehr, etwa 5× hinzufügen oder eine Inspiration öffnen.
* **Mausrad** zoomt, **Ziehen** verschiebt, und **Ganzer Baum** passt ihn ein.
* **Warteschlange:** Reihenfolge, Wissenskosten und Zeit. Umsortieren mit **Früher** und **Später**. **Wissen pro Minute** kann **Aus Plan** kommen.
* **Inspirationen** werden nicht erforscht: Sie öffnen sich, wenn eine Bedingung erfüllt ist. Klicke sie an, sobald du diesen Punkt erreicht hast.
* **Warteschlange erforscht ✓** markiert die Warteschlange als erforscht. **Als Text exportieren** gibt einen Plan zum Teilen aus. **Alles erforschen** und **Baum zurücksetzen** ersetzen nach Rückfrage die Entdeckungen deines Plans.

---

## Wiki

Nachschlageseiten aus den Spieldaten. Sie ändern deinen Plan nicht. Viele haben **Öffnen**-Knöpfe, die zwischen den Seiten springen.

### Item-Inspektor

Jedes Item, mit Filtern für Suche, Platz, Seltenheit, Nische, Ziel, Effekt, Quelle, Quellen-NPC und DLC. Die Suche ignoriert Akzente („e" findet „é") und filtert, sobald du beim Tippen innehältst.

* **Effekte** lesen sich wie die Tooltips des Spiels, einschließlich Flächen- und heroischer Effekte und der Verstärkung mit ihrer Bedingung. Fahre über einen blauen Ziel-Pool oder klicke ihn an, um seine Gebäude zu sehen: eine Zeile je Gebäude, mit Regionssymbolen, wo es in mehreren Regionen steht, und Land-/Schwemmland-Symbolen, wo es beide Varianten gibt.
* **Preis** in Münzen, oder Obsidian bei Tauschhändlern.
* **★** im Kopf markiert ein Item, und **★ Markiert** neben *Alle zurücksetzen* zeigt nur die markierten. Bietet ein Händler ein markiertes Item neu an, sagt der Planer es dir (siehe [Item-Angebote](#item-angebote)).
* **Quellen** als Reiter je Art (Fest, Händler, Auftrag, Schiffsbeute, Ehrengäste, Forschung, Rivale, Quest, Ruhmeshalle), jeweils mit ihren Chancen. Die Stufen eines Auftrags-NPCs teilen sich eine Zeile, die beste Chance ist golden, Ehrengäste zeigen ihren Seltenheits-Pool, hinter einer Questquelle steht **Questreihe öffnen**, und eine Forschungsquelle zeigt ihre Chance und **Im Forschungsplaner zeigen**.

### Inselatlas

**Inseln:** eine Karte je Insel, gefiltert nach Region und Größe.

![Der Inselatlas](docs/screenshots/1.0.0/wiki_atlas.png)
*Der Inselatlas: Plätze je Inselgröße und eine Karte für jede Insel.*

* **Bilder:** Pfeile wechseln zwischen Spiel-Artwork und Kachelkarte (braun Fels, sandfarben bebaubar, blau Wasser). Ein Klick öffnet die volle Größe, wo das Mausrad zoomt, Strg+C kopiert und **Speichern** sichert.
* **Werte:** Gesamtkacheln (Albion: Land und Sumpf; Aegyptus: trocken, fruchtbar und Schwemmland), Küsten mit Küstenkacheln, Bebaubarkeit von A (leicht) bis E (schwer) und geschätzte Höchstzahl der Häuser. Eine Tabelle darüber zeigt die Platzbereiche je Rohstoff-Einstellung. Aegyptus-Inseln mit kleinerer Version haben einen Umschalter auf der Karte.
* **Farben:** Grün ist gut, Rot ist schlecht. Woher sie kommen, steht unter [Schätzungen und Unbekanntes](#schätzungen-und-unbekanntes).

**Kartenvorlagen:** jeder Kartentyp und jede Größe, gezeichnet wie im Spiel, mit Inselplätzen, Drittparteien, Piraten und Cinis. Unter jeder Karte: Inseln je Größe und durchschnittliche bebaubare Kacheln. Der letzte Reiter zeigt die Karten der Kampagne für Latium und Albion.

### Fruchtbarkeiten

Die Sets des Kartengenerators je Region, Inselschwierigkeit und Einstellung *Fruchtbarkeiten*, mit Chancen je Platz.

### Religion

Jede Gottheit mit Artwork, lokalen Effekten je Hingabe-Meilenstein (mit dem Regler **Hingabe** siehst du die Werte), dominantem Effekt, Wunder, freigeschalteten Gebäuden und den vollständigen Ketten, die sie verstärkt.

### Verbrauch

Was eine Stufe braucht: wähle oben die Region und links die Stufe. Die Bedürfnisse sind nach Kategorie gruppiert (Nahrung, Öffentliche Dienste, Mode, Haushalt, Prachtbauten, Kultur), mit einer Linie zwischen zwei Kategorien. Je Bedürfnis: wann es freigeschaltet wird (die Einwohnerzahl einer Stufe, *von Anfang an* oder die Entdeckung, die es freischaltet), sein Gewicht für den Aufstieg der Stufe (als *Aufstieg zu …* über der Stufe) und seine Attribute; für Waren der Verbrauch je Wohnhaus und Minute, für eine eingegebene Zahl von Wohnhäusern, und wie viele Wohnhäuser eine Tonne pro Minute versorgt. Öffentliche Gebäude und Wunder stehen ebenfalls darin. Den Bedarfsverbrauch wählst du über der Tabelle: aus den Spieleinstellungen deines Plans oder eine der Optionen des Spiels (100 % bis 175 %). Items, Schutzgötter und andere Effekte, die den Verbrauch ändern, sind nicht eingerechnet.

**Übersicht** (oben in der linken Liste): für jedes Wohnhaus jeder Region die meisten Einwohner, die es bei voller Versorgung fassen kann. Die Spalten zeigen die Zahl der Bedürfnisse und teilen die Einwohner auf in:
* seine Bedürfnisse und die Bedürfnisse, die nur Effekte hinzufügen;
* die Radiuseffekte von Gebäuden (Epicure of Water, Schreine, ein Tempel für Stufen, die ihn nicht brauchen, …);
* Forschung, auch wo sie über ein anderes Gebäude wirkt (Thermopolia: +1 nahe Haferbrei-Ständen);
* den Schutzgott bei höchster Hingabe: seine lokalen Effekte beim letzten Meilenstein, seine Effekte als vorherrschender Schutzgott und sein Wunder (Ceres: +7; Sobek: +5 je Zisterne und Wasserkanal-Sammelbecken, in Aegyptus also +10);
* die Pracht von Amphitheater und Hippodrom;
* die Items, die du wählst.

Über der Tabelle wählst du den Schutzgott (*Bester Schutzgott*, *Kein Schutzgott* oder eine Gottheit, um etwa Ceres und Sobek zu vergleichen) und die Pracht jedes Wunders. **Items (n) …** öffnet die Itemliste: Hake die Items an, die zählen, jedes mit oder ohne Verstärkung (eine Villa oder ein Officium nimmt nur wenige auf), oder übernimm die Lieblingsausstattung einer Wohnstufe aus dem Gebäude-Sandkasten. Die Liste und der Tooltip der Spalte Items sagen, wovon die Einwohner eines Items abhängen: von der Reichweite seiner Villa, einer gelieferten Ware (Bäcker Augcrusta: +2, wo Brot geliefert wird), dem Gebäude, in das es eingesetzt ist (Iphitus von Iolia: um eine Spinnerei), oder der ganzen Insel (heroische Effekte). Fahre über eine Zahl für ihre Quellen, jede mit ihrem Symbol.

### Stadtstatus

Jeder Status mit seinen Attributen je Stufe: römische, regionale und gemischte Werte. Trage deine **Romanisierung** und **Bevölkerung** ein, um den Wert zu sehen, den das Spiel wirklich nutzt, einschließlich des Übergangs zum nächsten Status.

### Feste

Gruppiert nach dem, was sie auslöst: Attribute, Hingabe, Krieg oder Monumente.

* **Auslöser:** Trage das Attribut deiner Insel ein, um den Abstand je Summe zu sehen. Ein negatives Attribut startet kein Fest. Monument-Feste brauchen ein abgeschlossenes Monument-Ereignis.
* **Effekte:** gestaltet wie im Item-Inspektor, mit Tooltip auf Ziel-Pools. Manche Effekte sind im Spiel nur Text, die Werte stehen dann unter *Effekte bei der Rekrutierung*.
* **Die Entscheidung:** Geld oder Tonnen je Ware, je Spielphase. Das Spiel lost eine Ware aus.
* **Items als Belohnung:** Chancen und Items. Ein Klick auf ein Symbol öffnet den Item im Inspektor.

### Rivalen und Kaiser

**Rivalen:** Lieblingsgottheit und wo sie siedeln, Hauptquest, Bündniswirkung und die davon verstärkten Items, Item bei einer Niederlage, wie sie je Region bauen, passiver Handel je Phase sowie Vorlieben und Abneigungen mit dem Wert, den das Spiel prüft.

**Kaiser:**

* Vorlieben und Abneigungen aus ihren Eigenschaften. Ein Pfeil öffnet die zugehörigen Entscheidungen, mit dem, was sie ändern, und **Öffnen** zur Quest.
* Exklusive Aufträge.
* **Rufzonen** und **kaiserliche Titel** (Rebell, Prokonsul, Konsul) nebeneinander, wie in den Infotips des Spiels.
* **Rebellionswellen:** die Zeit bis zur nächsten Welle sowie Kriegsschiffe, Landungsschiffe und Truppen, mit Σ-Summen.

### Jahreszeiten

Die beiden Zyklen des Spiels auf zwei Seiten. Alles stammt aus den Spieldateien, und Knöpfe öffnen die jeweilige Quest. Die Rechner-Einstellungen für beide Zyklen stehen unter *Spieleinstellungen*.

![Die Vulkan-Seite des Reiters Jahreszeiten](docs/screenshots/1.0.0/wiki_seasons_volcano.png)
*Der Zyklus des Vulkans mit seinen Timern, dem ersten Ausbruch und den Effekten jeder Phase.*

**Vulkan (Latium):**

| Phase | Grundzeit | Zufällig dazu | Beim ersten Mal |
|---|---|---|---|
| Inaktiver Vulkan | 7:35 h | 0 bis 1:40 h | 1:30 bis 2:15 h |
| Erwachen | 20 min | 0 bis 10 min | |
| Ausbruch | 8 min | 0 bis 2 min | |
| Vulkanischer Winter | 50 min | 0 bis 10 min | |
| Blüte | 1:00 h | 15 bis 30 min, dazu die Zusatzzeit der drei Phasen darüber | |

* **Zyklus:** eine Zeitleiste mit dem kürzesten (10:08 h), längsten (12:47 h) und durchschnittlichen (etwa 11:28 h) Zyklus.
* **Erster Ausbruch:** Nimmst du die Quest an, stoppt der Timer, und der Ausbruch wartet auf die Geschichte. Er folgt dann etwa 10 Minuten nach Beginn des Erwachens. Lehnst du ab, wird ein laufender Timer auf 30 Minuten gesetzt.
* **Jede Phase:** Effekte mit ihren Ziel-Pools (fahre über ein blaues Ziel oder klicke es an, um seine Gebäude zu sehen), Erdstöße, Steinschlag, blockierte oder beendete Feste, pausierte Vorfall-Timer und die 25 Rohstoffe, die NPCs während Ausbruch und Vulkanischem Winter nicht verkaufen können.
* **Zufällige Rückkehr:** Das Erwachen kann ohne Ausbruch enden und zur Ruhephase zurückkehren. Das nächste Erwachen ist dann kürzer (×0,55).
* **Vulkanboden:** Effekte je Stufe, von Stufe 1 bis 5, und der Ausbruch, der sie bringt. Die Phasen markieren die Obsidian- und Fruchtbarer-Boden-Effekte, die er multipliziert, bis ×5.
* **Obsidian:** Startmenge, Nachschub je Ausbruch, Maximum je Inselgröße und die Hilfe für eine leere Insel.
* **Spieleinstellungen:** die Auswahl für Vulkanaktivität, Obsidian-Steinschlag und Erdstöße, mit ihren Änderungen in Prozent. Die Timer selbst lassen sich nicht ändern.
* **Entscheidungen des Statthalters:** die Pools, aus denen während Erwachen und Vulkanischem Winter gezogen wird.
* **Wie das Spiel es erklärt:** die Erklärfenster des Spiels.

![Die Nil-Seite des Reiters Jahreszeiten](docs/screenshots/1.0.0/wiki_seasons_nile.png)
*Das Jahr am Nil: nichts Zufälliges, aber die erste Erntezeit ist eine Stunde kürzer.*

**Nil (Aegyptus):**

* **Das Jahr** dauert 5:00 h: Shemu (Ernte) 3:00 h und Achet (Flut) 2:00 h. Nichts ist zufällig.
* **Beim ersten Mal:** Die erste Shemu dauert 2:00 h statt 3:00 h.
* **Effekte:** Shemu gibt Farmen im Schwemmland je Zyklus eine Ware mehr. Achet setzt sie auf ×0,25 und ändert Gesundheit und Brandschutz. Im Jahresschnitt ergibt das ×1,3 Ausstoß.
* **Beginn:** Die Hauptgeschichte schaltet den Zyklus ein, und Knöpfe öffnen diese Questreihen.
* **Außerdem:** Flusshöhe je Jahreszeit, Effekte nur auf menschliche Spieler und Hapyographie, die den Flut-Malus senkt, aber derzeit von nichts gewährt wird.

### Quests

Der **Questreihen-Explorer** zeigt jede Questreihe nach Gruppen, als **Diagramm** und **Tabelle**.

![Der Questreihen-Explorer](docs/screenshots/1.0.0/wiki_quests.png)
*Eine Questreihe als Tabelle und Diagramm, mit Startbedingungen und Belohnungen.*

* Klicke einen Schritt für Details an: Auftraggeber, Bedingungen, Zeitlimits, Belohnungen, Entscheidungen.
* **Entscheidungskosten** je Spielphase, wenn sie steigen. Von der Quest festgelegte Beträge bleiben, wie sie sind.
* **Aktionsschritte ausblenden** macht das Diagramm übersichtlicher. **Als PNG speichern** exportiert es. **Ungenutzte Quests zeigen** nimmt gestrichene Inhalte dazu. Die Suche findet Namen, Auftraggeber und interne Namen.

### Errungenschaften

Jede Errungenschaft mit Belohnung und Ruhm. Hake **erreicht** an, um sie zu deinem Ruhm zu zählen. **Vom Spiel geprüfte Bedingungen zeigen** enthüllt, was wirklich geprüft wird, manchmal strenger als der Hinweis, mit Sprüngen zu verknüpften Quests.

### Ruhmeshalle

Belohnungen je Region (Latium, Albion, Aegyptus, Imperium), angeordnet wie im Spiel. Klicke eine Belohnung an, um sie als **besessen** zu markieren; ihr Preis geht von deinem Ruhm ab. Ruhm kommt aus deinen abgehakten Errungenschaften und aus Community-Herausforderungen: Die lädt das Spiel von Ubisofts Servern, trage daher oben rechts bei **Community-Herausforderungen** ein, wie viele du abgeschlossen hast: **Lokale** bringen je 10 Ruhm, **globale** (alle Spieler arbeiten auf ein Ziel hin) je 50. Eine Stufe öffnet sich, sobald du in dieser Region genug ausgegeben hast. Belohnungen, die einen Spezialisten, eine Gottheit oder eine Entdeckung freischalten, verlinken darauf.

---

## Schätzungen und Unbekanntes

Diese App will exakt sein, aber manche Werte stehen nicht in den Spieldateien. Hier steht alles, was geschätzt, übertragen oder unbestätigt ist.

### Passiver Handel

| Wert | Stand | Was du tun kannst |
|---|---|---|
| **Rundenzeit der Händler** | Geschätzt aus **einer Messung** (1:02:06 auf Ecken, Groß, Latium mit Verheißung des Vulkans aktiv, 23 besiedelte Inseln). Sie wächst linear mit der Inselzahl, wodurch Runden über wenige Inseln kurz wirken. | Trage **Zeit zwischen Besuchen** aus der Statistik des Spiels ein. |
| **Zeit zwischen Besuchen** | Ein Wert je Händler, für alle seine Inseln. Der echte Wert unterscheidet sich je Insel. | Trage einen typischen Wert ein. |
| **Budget je Anlegen** | Annahme: Jedes Schiff kann sein volles Budget bei *jedem* Anlegen ausgeben, nicht einmal je Runde. | Vergleiche die Tonnen je Anlegen mit deinem Spiel. |
| **Nachschub-Grenze (Vorrat Normal)** | Annahme: Sie gilt gemeinsam für alle deine Inseln, die Ergebnisse sind bei vielen Inseln also niedrig. Mit Vorrat Unbegrenzt gilt sie nicht. | Prüfe es am Verlauf deines passiven Handels. |
| **Flotten der Statthalter** | Die Schiffszahlen stammen aus den Spieldateien. Jeder Schiffstyp steht dort einmal je Kultur, und der Planer nimmt an, dass nur die Schiffe einer Kultur fahren. | Vergleiche mit den Schiffen in deinem Spiel. |
| **Produktion der Statthalter** | Die Rate ist Produzenten × Ausstoß bei 100 %. Das setzt voll laufende Gebäude voraus und lässt den Eigenverbrauch des Statthalters außer Acht, der echte Überschuss kann also niedriger sein. | Betrachte sie als Obergrenze und prüfe das Lager seines Hafens. |
| **Lager der Statthalter** | Im Spiel teilen sich ihre Schiffe und deine Route ein Lager, der Planer zieht aber nichts gegeneinander ab. Deine Käufe im Hafen sind nicht durch ihr Handelsbudget begrenzt, was eine Annahme ist. | Plane nicht beides für dieselbe Ware mit voller Rate. |
| **Häfen der Statthalter** | Die Position setzt du selbst, und der Hafen lädt annahmegemäß so schnell wie ein einfacher Handelsposten. | Trage die Zeit der Route aus der Statistik des Spiels ein. |
| **Phasen der Piraten** | Kandis' zwei Budgets nennen keine Spielphase; das zweite gilt annahmegemäß ab seinem zweiten Schiff (mittleres Spiel), wie bei Caeso und Voada. Das erste Handelsschiff von Caeso und Voada fährt ab dem mittleren Spiel, das von Kandis von Anfang an (laut Spieldateien). | Vergleiche das Budget im Handelsfenster des Spiels. |
| **Kosten des passiven Handels** | Bezahlt wird nur, was eine Insel verbraucht, unter der Annahme, dass Schiffe den Rest bei vollem Lager dalassen. Die Bilanz gilt als Münzen pro Minute. Rabatte wie die besseren Preise des Konsuls sind nicht enthalten. | Betrachte es als gute Näherung. |

### Kacheln pro Ware: Ketten gegen Häuser

* **Transport wird nicht gezählt.** Eine über mehrere Regionen verteilte Kette braucht Handelsrouten, Schiffe und deren Zeit; der Vergleich wiegt nur das Land.
* **Die Arbeitskraft der Kette** und die **öffentlichen Gebäude, die die zusätzlichen Häuser bräuchten,** werden nicht gezählt: nur die Bewohner, die die Häuser fassen würden.
* **Kacheln eines Hauses** enthalten seinen Straßenanteil in Blöcken mit der Blocklänge der Seite Öffentliche Gebäude (11 Kacheln bei 7 Häusern je Reihe). Die Kacheln der Waren nutzen den oben eingestellten Straßenanteil.
* **Feste Plätze und Küste:** Minen, Steinbrüche und Flussgebäude (Lehmgrube, Glasschmelzer, Goldwäscher, Kornmühle, Störzucht) und Gebäude, die das Spiel nur an der Küste oder im Wasser erlaubt (Austernfarm, Sardinenhütte, Salzgärten, Herzmuschelfarm, …), und Gebäude in Aegyptus' Flussaue (die Ufer-Farmen, Wildgansjäger, …) kosten keine Bewohner, da dort kein Haus stehen könnte. Albions Moorgebäude zählen wie andere Gebäude: Trockengelegtes Moor trägt Häuser.
* **Minen und Steinbrüche** haben annahmegemäß ein freies Vorkommen, daher gewinnt die Kohlemine überall, wo Kohle gebraucht wird, gegen den Köhler.
* **Bestmöglich** gibt jedem Gebäude seinen eigenen besten Schutzpatron und seine eigene volle Villa und stellt alle Speicher in Reichweite um es herum (seit Spielversion 3.0.1 zählt nur der größte: +35 %). Wiederholbare Entdeckungen zählen einmal; Feste, Stadtstatus und der vorherrschende Schutzpatron sind nicht enthalten; Vulkan und Jahreszeiten folgen deinem Plan.
* **Items in Reichweite:** Ein angehaktes Item zählt, als stünden jedes versorgte Wohnhaus und jedes Haus stattdessen in seiner Reichweite.
* **Schutzpatrone:** Mit den Sandkasten-Favoriten bekommt jedes Gebäude seinen eigenen besten Schutzpatron, wie im Sandkasten; auf einer Insel wird nur einer verehrt.

### Handelsrouten

* **Fahrzeiten** sind Schätzungen: Luftlinie × Umweg auf der Kartenvorlage, Wind gemittelt über alle Richtungen. Überfahrtszeiten stammen aus dem Spiel. Im Spiel steuern Schiffe um Inseln herum, und der Wind dreht. Trage die Zeit aus der Statistik des Spiels ein, um sie zu ersetzen.
* **Eine eingetragene Zeit gilt als Rundfahrt eines Schiffs.** Ist dein Statistikwert der Abstand zwischen zwei beliebigen Schiffen der Route, multipliziere ihn mit der Schiffszahl.

### Ruhmeshalle

* Das Spiel lädt Stufen und Preise online, daher sind alle **aus dem Spielmenü übertragen**.
* Stufen: Latium II bei 50, III bei 160, IV bei 320, V bei 540, VI bei 980. Albion II bei 100, III bei 240, IV bei 500. Aegyptus II bei 75, III bei 200.
* **Ruhm je Errungenschaft** (Bronze 15, Silber 30, Gold 50) steht nicht in den Dateien. Er wurde im Spiel geprüft.
* **Community-Herausforderungen** und ihr Ruhm kommen von Ubisofts Servern (die Dateien enthalten nur den Text „Community: {}“), daher trägst du ein, wie viele du abgeschlossen hast. Der **Ruhm je Herausforderung** (lokal 10, global 50) steht auch nicht in den Dateien; er wurde im Spiel geprüft.

### Feste und Entscheidungen

* **Abstand:** Minuten = erste Summe ÷ Attribut. Das stimmt in zwei Ablesungen mit dem Tooltip des Spiels überein. **Wofür die späteren Summen gelten, ist unbekannt,** und die Seite sagt das.
* **Entscheidungskosten:** Betrag × (1 + Skalierung × Phasenfaktor), bei Waren dann ÷ Preis, abgerundet. Das stimmt mit drei Ablesungen überein (3 Bier früh, 96 Amphoren und 25.000 Münzen am Ende). Das Minimum von 1 t bei teuren Waren ist eine Annahme.
* **Quest-Entscheidungen** nutzen dieselbe Formel, die aber nur an Festen geprüft wurde.

### Öffentliche Gebäude und Stadtstatus

* **Gepflasterte Straßen ×1,5** stammt aus Spielerwissen und steht nicht in den Spieldateien.
* **Layouts** sind ideale Blöcke. Echte Städte erreichen weniger Wohnhäuser.
* **Schreine mit Bewohnern:** Die Dateien zeigen Mars, Ceres, Epona und die Sphinx. Isis, Sobek und Thoth geben andere Attribute.
* **Gemischter Status:** Die Dateien haben keine Romanisierungs-Schwellen, daher nutzt der Planer eine am Spiel geprüfte Formel.

### Inselatlas

* **Latium und Albion:** Kacheln, Küsten, Bebaubarkeit und Häuser sind von Hand gemessen. Fahre über einen Wert, um ihn mit den Inseldateien zu vergleichen.
* **Farben:** Latium und Albion nutzen eine von Hand bewertete Referenz. Aegyptus nutzt Drittel innerhalb der Größe, mit einigen von Hand bewerteten Werten. Die **Höchstzahl der Häuser** ist geschätzt.
* **Aegyptus:** Die Werte stammen aus den Inseldateien, noch ohne Messungen von Hand.

### Jahreszeiten und Vulkan

* **Rückkehr des Erwachens:** Die Dateien beschreiben die Felder der Zyklen nicht. Wie das Spiel die zwei Werte der Rückkehr (0,7 und 0,2) genau nutzt, ist nicht bekannt. Der durchschnittliche Zyklus und der Rechner zählen Rückkehren daher nicht mit.
* **NPC-Verkäufe:** NPCs können die 25 gelisteten Rohstoffe während Ausbruch und Vulkanischem Winter nicht verkaufen. Die Berechnung des passiven Handels wendet diese Sperre nicht an.
* **Beginn der Jahreszeiten:** Die Dateien zeigen, dass die Hauptgeschichte den Zyklus am Nil einschaltet, aber nicht, was geschieht, wenn die Story-Quest in den Spieleinstellungen aus ist.
* **Hapyographie:** Ihr Text sagt, der Flut-Malus halbiere sich, ihre Skalierung in den Dateien ergibt aber ×0,75 statt ×0,25. Derzeit gewährt sie nichts.

### Rivalen, Kaiser und Händler

* **Namen der Kaiser-Eigenschaften** haben keinen Spieltext und sind eigene Übersetzungen der App.
* **Rebellion:** `CombatStrengthFactor` ist bei jeder Welle 0, daher steht die Stärke als Einheitenzahl da. Timer der letzten Welle, Siegschwelle, Niederlage-Prozent und Loyalistenbonus stehen ohne Erklärung da, weil die Dateien sie nicht erklären. Welle 6 nutzt in den Dateien die Landungsflotte als Eskorte.
* **Manx' Fellmützen:** Die Dateien nennen diese Freischaltung, aber keine Quest vergibt sie. Die Seite zeigt *keine Quest gefunden*.

---

## Einschränkungen

* **Die Live-Pipe** ist eine experimentelle Spielfunktion unter Windows, und ein Update kann sie außer Betrieb setzen.
* **Spiel-Updates:** Die Daten sind eine Momentaufnahme, und eine neue Spielversion braucht einen neuen Export.
* **Pläne sind Durchschnitte.** Die App rechnet mit gleichmäßiger Produktion pro Minute: ohne Lagerstände, Anlaufzeit oder Vorfälle.
* **Passiver Handel wird je Ware und Insel berechnet,** nicht simuliert. Schiffe und Lager werden nicht über die Zeit verfolgt.
* **Handelsrouten wirken nicht zurück:** Eine Route mit zu wenigen Schiffen warnt dich, aber der Rechner geht weiter davon aus, dass die Waren ankommen. Das gilt auch für den Hafen eines Statthalters, wenn die Route seine Produktion nicht abholen kann.
* **Unterhalt** in der Bilanz umfasst Produktionsgebäude, keine öffentlichen Gebäude.

---

## Für Entwickler

### Aus dem Quellcode starten

Benötigt [uv](https://docs.astral.sh/uv/), das Python und PySide6 automatisch installiert.

```
uv sync
uv run python -m paxplanner
```

### Spieldaten aktualisieren

Nach einem Spiel-Update die Daten mit dem Asset Extractor neu exportieren. Das Spiel muss installiert und seine RDA-Dateien müssen entpackt sein.

```
cd "..\Asset Extractor"
extract.cmd
uv run python -m assetextractor.conversion.paxplanner.build_all --game-version "3.0.1733841" --app-dir "..\anno117-paxplanner\paxplanner\data\game"
```

`--no-icons` überspringt die langsame Symbolumwandlung, wenn sich nur Daten geändert haben. Der Inselatlas braucht außerdem [FileDBReader](https://github.com/anno-mods/FileDBReader) (`filedb_reader` in der `config.json` des Asset Extractors, mit dem Ordner `FileFormats` daneben).

Jeder Datensatz ist ein eigenes Skript in `assetextractor/conversion/paxplanner/`. Von Hand gepflegte Werte liegen daneben: `hall_of_fame_layout.json` und `island_atlas/`.

### Ein Release bauen

```
build.bat        # Windows -> dist\Anno117Planner\Anno117Planner.exe
./build.sh       # Linux   -> dist/Anno117Planner/Anno117Planner
```

Der Update-Hinweis liest die neueste Version von `Taludas/Anno-117-Planner` (`paxplanner/update.py`): Tag mit der Versionsnummer (`v1.6.0`), das Windows-Archiv als `.zip` anhängen, das Linux-Archiv mit `linux` im Namen. Entwürfe und Vorabversionen werden nicht angeboten.

### Übersetzungen

Schema, Spezifikation und Konformitätsbeispiele der Version des Austauschformats, der der Planer folgt, liegen unverändert in `tests/exchange_format/` (welche Version, steht in dessen README); `tests/test_exchange_conformance.py` liest jedes Beispiel und prüft den Export des Planers gegen das Schema. Für eine neuere Version kopierst du deren `schema/`, `fixtures/` und `spec/` darüber.

Die Texte der App liegen in `paxplanner/data/i18n/<sprache>.json`, mit `english.json` als Referenz. Spielbegriffe kommen aus dem Spiel. `uv run pytest` prüft, ob jede Sprache alle Schlüssel und Platzhalter hat.

### Rechenhinweise

* **Bedürfnisverbrauch pro Minute** = Wohnhäuser × Verbrauchsrate × Schwierigkeitsfaktor × (1 + Verbrauchsmodifikatoren).
* **Bewohner je Wohnhaus** = die Summe des Attributs *Population* der versorgten Bedürfnisse.
* **Arbeitskraft** = Bewohner × Arbeitskraftfaktor der Stufe.
* **Leistung je Gebäude** = Menge × 60 / Zykluszeit × (100 + Grundbonus) × (100 + Produktivitätsbonus) / 10.000. Zusatzleistung derselben Ware ist kostenlos: Sie braucht keine Vorprodukte.
* **Unterhalt:** Arbeitskraft- und Geldunterhalt enthalten den Unterhaltsprozentsatz der Schwierigkeit.
* **Lokale Effekte des Schutzpatrons** wachsen mit dem *BuffScaling* des höchsten erreichten Hingabe-Meilensteins.
* **Kacheln** = Gebäudefläche + Feldmodule + Freifläche (Wälder, Wiesen, Sumpf) + Lagerhaus-Anteil, dazu ein einstellbarer Straßenanteil auf Gebäude.
* **Passiver Handel je Insel** = min(Tonnen je Anlegen, Lagergrenze) ÷ Minuten zwischen Besuchen, höchstens Nachschub ÷ Inseln.

---

## Danksagung

* [Asset Extractor](https://github.com/anno-mods/asset-extractor) von DuxVitae.
* [anno117-game-connector](https://github.com/anno-mods/anno117-game-connector), für das Protokoll der Statistik-Pipe.
* [Anno 117 Seed Finder](https://github.com/Taludas/Anno-117-Seed-Finder), für die Inselpositionen der Kartenvorlagen.
* [Anno 117 savegame exchange format](https://github.com/anno-mods/anno-117-savegame-exchange-format) (MIT): das Auslesen von Spielständen und die Umwandlung in einen Plan sowie die Spezifikation der Austauschdateien.
* Anno 117 Layout Tool: das Dekodieren der Spielstände. [RdaConsole](https://github.com/anno-mods/RdaConsole) und [FileDBReader](https://github.com/anno-mods/FileDBReader), auf Wunsch für den Spielstand-Import geladen.
* Schriften: Playfair Display SC und Marcellus (SIL Open Font License).

Fanprojekt, nicht mit Ubisoft verbunden. Spieldaten und Symbole © Ubisoft.