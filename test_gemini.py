import os
from dotenv import load_dotenv
from google import genai

load_dotenv()

client = genai.Client(
    api_key=os.environ["GEMINI_API_KEY"]
)

MODELE = "gemini-3.5-flash-lite"

try:
    rep = client.models.generate_content(
        model=MODELE,
        contents="Explique-moi les réseaux informatiques simplement."
    )

    print(rep.text)

except Exception as e:
    print("ERREUR :", e)