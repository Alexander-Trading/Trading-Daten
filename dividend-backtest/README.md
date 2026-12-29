# Dividend Capture – Trade Republic 2026

## Starten (kostenlose Variante)

1. ZIP entpacken. Python 3.10 oder neuer installieren, falls noch nicht vorhanden: https://www.python.org/downloads/ (Windows: bei Installation „Add Python to PATH“ aktivieren).
2. Windows: `START_WINDOWS.bat` doppelklicken. macOS/Linux: Terminal im entpackten Ordner öffnen und `bash START_MAC_LINUX.sh` ausführen.
3. Internetverbindung erforderlich. Die Pakete (yfinance, pandas, pypdf, openpyxl) werden einmalig installiert. Der erste vollständige Lauf über viele Tausend ISINs kann mehrere Stunden dauern; Yahoo kann die Anzahl der Abfragen begrenzen. Nicht ständig neu starten, sondern bei einem Rate-Limit später mit exakt demselben Befehl fortfahren. Erfolgreich heruntergeladene Daten werden lokal wiederverwendet.
4. Nach dem Lauf befindet sich `Dividenden_Backtest_2026.xlsx` im Unterordner `backtest_ergebnis`. Diese Datei in den Chat hochladen. Es werden auch CSV-Dateien ausgegeben.

Es werden **keine Trades ausgeführt**, keine Trade-Republic-Zugangsdaten benötigt und keine kostenpflichtigen Abonnements angelegt. Daten für persönliche Forschung nur im Rahmen der Anbieterbedingungen verwenden.

## Testlogik

- Offizielles aktuelles deutsches Trade-Republic-Handelsuniversum (PDF), ausschließlich Abschnitt Aktien bis ETF. ISIN-Prüfziffern werden geprüft, Fehler werden ausgewiesen. Es gibt keine feste Begrenzung auf 500 oder 6.500 Titel. Das aktuelle PDF beinhaltet wesentlich mehr Einträge als manche ältere Supportangaben.
- Yahoo-ISIN-Suche und historische Tagesdaten ab 2022 (für den Rückblick auf mindestens drei Ausschüttungen auch bei jährlichen Zahlern). Yahoo-Kurse ohne Dividendenanpassung, in der Regel splitbereinigt; Kurse werden in EUR umgerechnet. Wechselkurslücken über fünf Kalendertage werden nicht gefüllt.
- Zeitraum standardmäßig 01.01.2026–28.12.2026, Startkapital 2.500 €, jeweils eine Position mit ganzen Aktien (splitnormalisierte Kursbasis). Kandidaten müssen mindestens 1 % Einzelbruttorendite, mindestens drei vollständig aufgeholte vorherige Dividendenabschläge und einen geschätzten Median-Tagesumsatz von 1 Mio. EUR über 20 Handelstage haben. Fehlende Erholungsdaten schließen einen Kauf aus.
- Rangfolge bei mehreren Kandidaten: kürzeste durchschnittliche Erholungszeit, höhere Einzelrendite, höhere Liquidität, niedrigere Volatilität, ISIN als stabiler Gleichstand. Das ist eine deterministische Näherung unserer Kriterien; ohne historische Fundamentaldaten wird Unternehmensqualität nicht separat bewertet. Kein Blick auf tatsächliche künftige Erholungsdauer bei der Auswahl.
- Kauf am letzten Handelstag vor Ex-Tag anhand Schlusskurs zuzüglich halbem angenommenen Spread. 1 € Kaufgebühr, 1 € Verkaufsgebühr, 0,2 % angenommener gesamter Spread. Verkauf frühestens am Ex-Tag: Wenn der modellierte Geldkurs den exakten Break-even einschließlich Gebühren erreicht, rechnet das Modell mit Verkauf exakt zu diesem Limit. Der Dividendenanspruch zählt NICHT zum Break-even. Nicht gleichzeitig investiert; nach Verkauf darf auf demselben Datum ein neuer Kauf erfolgen. Die Reihenfolge grenzüberschreitender Schlusskurse am gleichen Tag ist mangels Intraday-Daten nur eine Annahme.
- Dividende separat, keine Steuern oder ADR-Gebühren. Ohne verifizierten Auszahlungstermin wird sie als offene Forderung bewertet und NICHT als frei verfügbares Kapital behandelt. Optional bestätigte Auszahlungstage aus offizieller Quelle in `ZAHLUNGEN_VORLAGE.csv` eintragen. Dazu gehört auch das Ankündigungsdatum (falls bekannt); `dividend_native` ist optional und muss in der normalen Originalwährung angegeben werden, nicht etwa in Pence. Nur Einträge mit Quellenfeld werden berücksichtigt. Historische Ex-Tage müssen in Yahoo gefunden worden sein. Beispielspalten: isin,ex_date,payment_date,announced_on,dividend_native,source. Datumsformat YYYY-MM-DD. Bei fehlendem FX am Zahltag bleibt die Forderung offen.
- Offene Positionen werden zum zuletzt verfügbaren Referenzkurs inkl. modelliertem halben Spread bewertet. Veraltete Schlusskurse werden gekennzeichnet. Bei keinem passenden Kandidaten ist die nominale unveränderte Einzahlung kein nachgewiesenes Marktergebnis. Die Abdeckung und Fehler unbedingt prüfen.

## Wichtige Einschränkungen

**Kein exakter Trade-Republic-Backtest:** Die aktuelle Liste beweist nicht, welche Instrumente zu jedem früheren Tag handelbar waren; delistete Aktien fehlen möglicherweise und heutige Neuzugänge können zu früh in der Liste stehen. Die Yahoo-ISIN-Zuordnung wird nicht unabhängig verifiziert; doppelte Yahoo-Ticker mit verschiedenen ISINs werden aus Vorsicht ausgeschlossen. CSV-Overrides ermöglichen manuell geprüfte Zuordnung. Referenzkurse, Währungen und Handelskalender können sich vom tatsächlichen deutschen Ausführungsplatz unterscheiden. Historische Spread-, Orderbuch- und Qualitätsdaten fehlen. Schlusskurse zeigen nicht den tatsächlichen Intraday-Zeitpunkt der Erholung; der Break-even-Verkauf ist eine modellierte Limit-Ausführung. Bei Splits ist die historische Stückzahl wegen der splitnormalisierten Yahoo-Preise nur angenähert. Datenprovider können fehlende Dividenden oder fehlerhafte historische Kurse liefern; die ausgewiesene Abdeckung misst technisch verfügbare Daten, nicht deren Vollständigkeit. Es erfolgt keine automatische Quellenverifikation je Ereignis. Standardmäßig wird unterstellt, dass ein retrospektiv in Yahoo verzeichneter Ex-Tag vor dem Kauftag bekannt war. Mit `--require-confirmation` sind nur einwandfrei dokumentierte und rechtzeitig angekündigte Ereignisse mit Quellenangabe zulässig (ohne entsprechende CSV dann keine Trades). Ergebnisse sind eine Schätzung, keine Gewinngarantie.

## Erweiterte Aufrufe (optional)

Windows nach Installation im Terminal: `.venv\Scripts\python.exe backtest.py ...`
macOS/Linux: `.venv/bin/python backtest.py ...`

- Kleiner Funktionstest ohne lange Wartezeit: `--limit 10 --out pilot` (nur Pilot, nicht repräsentativ).
- Wenn automatischer PDF-Abruf fehlschlägt: offizielles PDF von https://assets.traderepublic.com/assets/files/DE/Instrument_Universe_DE_de.pdf speichern, dann `--pdf Instrument_Universe_DE_de.pdf` anhängen.
- Manuell verifizierte Handelsliste: `--universe-csv liste.csv` mit Spalten `isin,name,ticker` (ticker optional). Bei historischer Liste Gültigkeitszeitraum extern nachweisen.
- Nur Cache erneut simulieren: `--offline`. PDF/Liste muss bereits vorliegen. Neue Filter ändern nicht die gecachten Kurse; `--end` muss gleich bleiben. Ein neuer Lauf im gleichen Ausgabeordner überschreibt die Excel-/CSV-Ergebnisdateien.
- Durchschnitt maximal 3 Handelstage: `--max-avg 3`.
- Andere Mindestdividende: `--min-yield 0.008` (= 0,8 %).
- Andere Spread-Annahme: `--spread 0.004` (= 0,4 % gesamt).
- Kein Verkauf und Kauf am gleichen Datum: `--next-day`.
- Nur bestätigte Ereignisse: `--payments ZAHLUNGEN_VORLAGE.csv --require-confirmation`.
- Nach Jahresabschluss Enddatum ändern: `--end 2026-12-31` (nur wenn der Tag vergangen ist und Daten dafür publiziert wurden).
- Tests starten: `python -m unittest -v test_backtest.py` (synthetische Daten, keine echten Ergebnisse).

## Ergebnisdateien

- Zusammenfassung: Kapital, Rendite, bezahlte Bruttodividenden, offene Forderungen, Gebühren, maximaler Drawdown, Datenabdeckung und Modellannahmen.
- Trades: jeder Kauf, Verkauf, Stückzahl, Einzelrendite, frühere Erholungen, Zielkurs und Dividendengutschrift. Offene Trades haben leeres Verkaufsdatum.
- Depot: tägliche Liquidität, Marktwert und offene Dividendenansprüche.
- Kandidaten/Ausschlüsse: alle analysierten Ex-Ereignisse und Ausschlussgründe.
- Abdeckung: sämtliche versuchten ISINs samt Ticker, Währung, Preiszeitraum und Abruffehler; `universe_scan_complete` zeigt, ob die komplette Liste abgearbeitet wurde.
- Universum/PDF_Pruefung: bearbeitete Liste und erkannte auffällige Zeilen.

Quellen: offizielles Trade-Republic-PDF oben, https://github.com/ranaroussi/yfinance und https://de.hilfe.yahoo.com/kb/SLN2311.html .

## GitHub Actions

Auf dem dedizierten Branch `dividend-capture-2026` führt `.github/workflows/dividend-backtest.yml` den Abruf aller ISINs und die Simulation auf einem GitHub-Runner aus. Ausgelöst wird der Lauf durch den ersten Push auf den Branch. Der Runner speichert ausschließlich die Ergebnisdateien als kurzlebiges Artefakt, keine historischen Rohkursdateien und keine Broker-Daten im Repository. Der Workflow ist auf ca. 5,4 Stunden Datenabruf begrenzt; ein vorzeitiger Stopp oder fehlende Daten werden als Teilresultat kenntlich gemacht. Ein GitHub-Runner und Yahoo können den Abruf begrenzen. Nicht vollständig abgedeckte Aktien bleiben in der Fehlerliste. Der Standard-Branch bleibt unverändert. Ohne offizielle Zahlungsdaten bleiben Dividenden offene Forderungen.

## Korrektur nach dem ersten Vollscan (29.12.2026)

Der erste Lauf (52399705670) untersuchte 11.458 ISINs und erhielt 11.102 verwendbare Datenreihen. Sein Ergebnis unterschätzte die Dividenden, weil während einer offenen Position nur die erste Ausschüttung gebucht wurde. Der Code berücksichtigt jetzt sämtliche Ex-Tage einer gehaltenen Position und summiert die Auszahlungen. Die bestätigten Zahlungstage der fünf tatsächlich gehandelt simulierten Aktien aus dem ersten Lauf wurden aus offiziellen Unternehmensquellen ergänzt. Der erste Ergebnisanhang bleibt aus Gründen der Nachvollziehbarkeit unverändert; er darf nicht als korrigierter Endwert verwendet werden. Die Zahlungsdatei deckt nur diese fünf Titel ab, nicht das vollständige Universum.
