import logging

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s %(name)s: %(message)s"
)

from src.config import settings
from src.agents.detail_agent import extract_details_from_text

print("Provider:", settings.llm_provider)
print("Model:", settings.groq_model)

cases = [
    ("ENGLISH", "My washing machine is making a strange noise. My house is near D-Mart. Please visit between 2 PM and 4 PM."),
    ("HINDI", "मेरी वॉशिंग मशीन से अजीब आवाज़ आ रही है। मेरा घर डी-मार्ट के पास है। कृपया दोपहर 2 बजे से 4 बजे के बीच आइए।"),
    ("VAGUE_TIME", "Come sometime after lunch, maybe."),
    ("SAFETY", "My refrigerator has a burning smell and smoke coming out."),
    ("DO_NOT_CALL", "Do not call me again.")
]

for name, message in cases:
    print(f"\n========== {name} ==========")
    result = extract_details_from_text(message)
    print(result.model_dump_json(indent=2))

print("\nLIVE GROQ VERIFICATION COMPLETED")
