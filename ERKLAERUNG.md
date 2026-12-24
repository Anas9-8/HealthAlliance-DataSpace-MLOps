# HealthAlliance: einfach erklärt

## Was macht das Projekt?

Das Projekt zeigt den ganzen Weg eines Vorhersage-Modells: Daten vorbereiten, trainieren, Versionen speichern, Anfragen beantworten und alles protokollieren. Das Beispiel: Kommt ein Patient innerhalb von 30 Tagen wieder ins Krankenhaus?

## Schritt für Schritt

1. Ein Skript lädt einen öffentlichen Datensatz mit 101.763 Klinik-Aufenthalten aus den USA.
2. Das Training baut 100 Entscheidungsbäume. Zusammen heißen sie Random Forest.
3. MLflow speichert jede Modell-Version mit ihren Messwerten.
4. Eine Web-Schnittstelle nimmt fünf Angaben an, zum Beispiel das Alter. Alle Bäume stimmen ab.
5. Jede Antwort wird mit der Modell-Version in der Datenbank gespeichert.
6. Prometheus sammelt Messwerte, damit man sieht, ob der Dienst läuft.

## Warum diese Werkzeuge?

- **scikit-learn:** Eine bekannte Bibliothek für einfache Modelle.
- **MLflow:** Man weiß immer, welches Modell welche Qualität hatte.
- **FastAPI:** Andere Programme können das Modell damit fragen.
- **PostgreSQL:** Dort liegt das Protokoll aller Antworten.
- **Docker Compose:** Es startet alle Dienste zusammen.
- **Kubernetes und Terraform:** Die Dateien zeigen, wie man den Dienst betreiben könnte. Terraform wurde nur geprüft, nie ausgeführt.

## 10 Fragen im Vorstellungsgespräch

**1. Wie gut ist das Modell?**

Schwach. ROC-AUC ist 0,63. Raten wäre 0,5. Von 100 Warnungen sind nur 17 richtig.

**2. Warum zeigen Sie ein schwaches Modell?**

Es geht um den Weg um das Modell herum. Und ehrliche Zahlen sind wichtiger als schöne Zahlen.

**3. Sind das echte Patientendaten?**

Es ist ein öffentlicher, anonymer Datensatz aus den USA von 1999 bis 2008.

**4. Arbeiten Sie mit den genannten Kliniken zusammen?**

Nein. Die Namen im Code sind nur Beispiele.

**5. Ist das System DSGVO-konform?**

Nein, das hat niemand geprüft. Die Dokumente beschreiben nur, worauf man achten müsste.

**6. Was bedeutet MLOps?**

Alles, was nach dem Training kommt: Versionen, Betrieb, Überwachung und neues Training.

**7. Warum speichern Sie jede Antwort?**

Man kann später prüfen, welches Modell was gesagt hat.

**8. Läuft es in der Cloud?**

Nein. Es läuft auf dem eigenen Rechner. In den automatischen Tests startet es kurz in einem Test-Cluster.

**9. Wie würden Sie das Modell verbessern?**

Mehr und bessere Angaben, zum Beispiel Diagnosen. Danach die Wahrscheinlichkeiten kalibrieren.

**10. Welchen Teil hat KI geschrieben?**

Ein großer Teil des Codes entstand mit KI-Werkzeugen. Wichtig ist, die Teile und ihre Grenzen erklären zu können.

## Vorführung in 2 Minuten

1. Seite öffnen und zuerst sagen: Das Modell ist schwach, es geht um den Weg.
2. Den Regler „frühere Aufenthalte“ bewegen. Die Bäume ändern ihre Stimme, der Zeiger bewegt sich.
3. Das Protokoll rechts zeigen: Jede Antwort wird gespeichert.
4. Zu den Zahlen gehen: 17 von 100 Warnungen sind richtig.
5. Den Ablauf unten zeigen und einen Schritt genauer erklären.
