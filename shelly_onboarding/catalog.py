"""Model identifiers are stable plan keys. Manufacturer and UI capabilities live here."""
def shelly(label, outputs, *features, category="Sonstige"):
    return dict(manufacturer="Shelly", label=label, outputs=outputs,
                features=list(features), category=category)


CATALOG = {
    "plug": shelly("Shelly Plug (RPC)", 1, "initial", "led"),
    "shelly2pmg4": shelly("Shelly 2PM Gen4", 2, "initial", "cover"),
    "shellyprodm1pm": shelly("Shelly Pro Dimmer 1PM", 1, category="Licht"),
    "shellyprodm2pm": shelly("Shelly Pro Dimmer 2PM", 2, category="Licht"),
    "shellyplussmoke": shelly("Shelly Plus Smoke", 0, "expiry", category="Sicherheit"),
}
MODELS = {key: model["label"] for key, model in CATALOG.items()}
