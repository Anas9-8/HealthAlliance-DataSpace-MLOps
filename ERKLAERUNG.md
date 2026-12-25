# HealthAlliance: einfach erklärt

## Was macht das Projekt?

Patienten gehen aus dem Krankenhaus nach Hause. Vorher müssen einige Dinge erledigt sein. Danach kann das Team einige Patienten anrufen, aber nicht alle. Das Programm zeigt: Was fehlt noch? Und wen rufen wir zuerst an? Die Menschen entscheiden.

## Schritt für Schritt

1. Das Team gibt wenige Angaben ein: Alter, Zahl der Diagnosen, Zahl der Medikamente, frühere Aufenthalte.
2. Feste Regeln zeigen die Pflicht-Aufgaben. Beispiel: Ab drei Medikamenten gehört ein Medikationsplan dazu. Zu jeder Regel steht der Paragraf.
3. 100 Entscheidungsbäume stimmen ab. Aus den Stimmen entsteht die Reihenfolge für die Anrufe.
4. Das Team ruft an. Wer nicht anruft oder eine Aufgabe weglässt, schreibt den Grund dazu.
5. Alles wird in der Datenbank gespeichert, mit der Version des Modells.

## Warum diese Werkzeuge?

- **scikit-learn:** eine bekannte Bibliothek für einfache Modelle.
- **FastAPI:** Andere Programme können damit Fragen stellen.
- **PostgreSQL:** Hier liegen alle Antworten und Entscheidungen.
- **MLflow und DVC:** Man weiß immer, welche Daten und welches Modell benutzt wurden.
- **Airflow:** startet wiederkehrende Aufgaben, zum Beispiel ein neues Training.
- **Docker und Kubernetes:** starten alle Teile zusammen. Kubernetes läuft nur im automatischen Test.

## 10 Fragen im Vorstellungsgespräch

**1. Welches Problem löst das Projekt?**

Eine Vorhersage allein hilft niemandem. Hier wird daraus eine Liste, mit der ein Team arbeiten kann.

**2. Wie gut ist das Modell?**

Schwach. ROC-AUC ist 0,63, Raten wäre 0,5. Wer 20 % der Patienten anruft, findet damit 34 % der Rückkehrer. Beim Losen wären es 20 %.

**3. Warum benutzen Sie dann ein Modell?**

Nur für die Reihenfolge freiwilliger Anrufe. Pflicht-Aufgaben hängen nie vom Modell ab.

**4. Woher kommen die Regeln?**

Aus dem Rahmenvertrag Entlassmanagement nach § 39 SGB V. Meine Liste ist ein gekürztes Beispiel.

**5. Wer entscheidet?**

Immer ein Mensch. Wer etwas weglässt, muss einen Grund nennen. Der Grund wird gespeichert.

**6. Sind das echte Patientendaten?**

Die Patienten auf der Seite sind erfunden. Trainiert wurde mit einem öffentlichen, anonymen Datensatz aus den USA.

**7. Darf man das im Krankenhaus benutzen?**

Nein. Es ist kein Medizinprodukt, und der Datenschutz wurde nicht geprüft.

**8. Was passiert, wenn die Datenbank ausfällt?**

Dann gibt es keine Antwort. Eine Antwort ohne Protokoll wäre hier schlechter als keine.

**9. Wie würden Sie das Modell verbessern?**

Mit besseren Angaben, zum Beispiel der Art der Diagnose, und mit Daten aus dem eigenen Haus.

**10. Welchen Teil hat KI geschrieben?**

Ein großer Teil des Codes entstand mit KI-Werkzeugen. Ich habe die Aufgabe festgelegt und kann die Teile und ihre Grenzen erklären.

## Vorführung in 2 Minuten

1. Die Seite öffnen und den Rundgang starten: Akten, Pflichten, Abstimmung, Liste, Anruf.
2. Zeigen, dass die Pflichten bei allen gleich geprüft werden, auch wenn das Modell „niedrig“ sagt.
3. Unten einen Patienten von der Liste nehmen und einen Grund eintragen.
4. Den Regler „frühere Aufenthalte“ bewegen. Die Bäume stimmen neu ab.
5. Ehrlich enden: Zwei von drei Rückkehrern findet das Modell nicht.
