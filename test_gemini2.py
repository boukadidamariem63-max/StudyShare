import os
import time
from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

print("--- Modèles disponibles avec ta clé ---")
try:
    for m in client.models.list():
        actions = getattr(m, "supported_actions", None) or []
        if "generateContent" in actions:
            print(m.name)
except Exception as e:
    print("ERREUR liste :", str(e)[:200])

# Remplace par 2 ou 3 noms de la liste ci-dessus (sans le préfixe "models/")
MODELES = ["gemini-3.5-flash-lite"]


def test(modele, avec_recherche):
    config = None
    if avec_recherche:
        config = types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())])
    mode = "recherche" if avec_recherche else "simple"
    try:
        rep = client.models.generate_content(
            model=modele, contents="Dis bonjour en une phrase.", config=config)
        print("OK  ", modele, mode, "->", (rep.text or "")[:60])
    except Exception as e:
        print("ERR ", modele, mode, "->", str(e)[:110])


print("\n--- Tests ---")
for modele in MODELES:
    test(modele, False)
    time.sleep(3)
    test(modele, True)
    time.sleep(3)