"""Local turn instructions. Road names come from the routing data unchanged."""
LOCALES = dict(de="de-DE", en="en-US", fr="fr-FR", it="it-IT", es="es-ES",
               fi="fi-FI", sv="sv-SE", nl="nl-NL", cs="cs-CZ")
WAYPOINT = dict(de="Zwischenziel", en="Waypoint", fr="Étape", it="Tappa", es="Parada",
                fi="Välietappi", sv="Delmål", nl="Tussenstop", cs="Průjezdní bod")
PHRASES = {
    "fr": ("Vous êtes arrivé à destination", "Démarrez", "Au rond-point, prenez la sortie numéro {}",
           "Entrez dans le rond-point", "Sortez du rond-point", "Faites demi-tour",
           "Serrez à gauche", "Serrez à droite", "Tournez à gauche", "Tournez à droite",
           "Tournez légèrement à gauche", "Tournez légèrement à droite", "Tournez franchement à gauche",
           "Tournez franchement à droite", "Continuez tout droit", " sur "),
    "it": ("Destinazione raggiunta", "Parti", "Alla rotatoria prendi l’uscita numero {}",
           "Entra nella rotatoria", "Esci dalla rotatoria", "Fai inversione di marcia",
           "Mantieni la sinistra", "Mantieni la destra", "Gira a sinistra", "Gira a destra",
           "Gira leggermente a sinistra", "Gira leggermente a destra", "Svolta a gomito a sinistra",
           "Svolta a gomito a destra", "Prosegui dritto", " su "),
    "es": ("Has llegado a tu destino", "Inicia la ruta", "En la rotonda toma la salida número {}",
           "Entra en la rotonda", "Sal de la rotonda", "Da la vuelta",
           "Mantente a la izquierda", "Mantente a la derecha", "Gira a la izquierda", "Gira a la derecha",
           "Gira ligeramente a la izquierda", "Gira ligeramente a la derecha", "Gira bruscamente a la izquierda",
           "Gira bruscamente a la derecha", "Sigue recto", " por "),
    "fi": ("Olet saapunut määränpäähän", "Lähde liikkeelle", "Valitse liikenneympyrästä liittymä numero {}",
           "Aja liikenneympyrään", "Poistu liikenneympyrästä", "Tee U-käännös",
           "Pysy vasemmalla", "Pysy oikealla", "Käänny vasemmalle", "Käänny oikealle",
           "Käänny loivasti vasemmalle", "Käänny loivasti oikealle", "Käänny jyrkästi vasemmalle",
           "Käänny jyrkästi oikealle", "Jatka suoraan", ", "),
    "sv": ("Du är framme", "Starta rutten", "Ta avfart nummer {} i rondellen",
           "Kör in i rondellen", "Kör ut ur rondellen", "Gör en U-sväng",
           "Håll till vänster", "Håll till höger", "Sväng vänster", "Sväng höger",
           "Sväng svagt vänster", "Sväng svagt höger", "Sväng skarpt vänster",
           "Sväng skarpt höger", "Fortsätt rakt fram", " på "),
    "nl": ("Bestemming bereikt", "Vertrek", "Neem op de rotonde afslag nummer {}",
           "Rijd de rotonde op", "Verlaat de rotonde", "Keer om",
           "Houd links aan", "Houd rechts aan", "Sla linksaf", "Sla rechtsaf",
           "Sla iets linksaf", "Sla iets rechtsaf", "Sla scherp linksaf",
           "Sla scherp rechtsaf", "Ga rechtdoor", " op "),
    "cs": ("Jste v cíli", "Vyjeďte", "Na kruhovém objezdu použijte výjezd číslo {}",
           "Vjeďte na kruhový objezd", "Opusťte kruhový objezd", "Otočte se",
           "Držte se vlevo", "Držte se vpravo", "Odbočte vlevo", "Odbočte vpravo",
           "Odbočte mírně vlevo", "Odbočte mírně vpravo", "Odbočte ostře vlevo",
           "Odbočte ostře vpravo", "Pokračujte rovně", " na "),
}


def instruction(action, modifier, road, number, language):
    words = PHRASES[language]
    if action == "arrive":
        return words[0]
    if action in ("roundabout", "rotary", "roundabout turn"):
        return words[2].format(number) if number else words[3]
    if action in ("exit roundabout", "exit rotary"):
        return words[4]
    if modifier == "uturn":
        return words[5]
    directions = ("left", "right", "slight left", "slight right", "sharp left", "sharp right")
    if action == "depart":
        index = 1
    elif modifier not in directions:
        index = 14
    elif action in ("fork", "merge", "on ramp", "off ramp", "end of road"):
        index = 6 + int(modifier.endswith("right"))
    else:
        index = 8 + directions.index(modifier)
    return words[index] + (words[15] + road if road else "")
