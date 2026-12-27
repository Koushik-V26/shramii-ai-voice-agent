import logging
from src.agents.detail_agent import extract_details_from_text

logging.basicConfig(
    level=logging.WARNING,
    format="%(levelname)s: %(message)s"
)

test_cases = {
    "ENGLISH": (
        "My washing machine is making a strange noise. "
        "My house is near D-Mart. Please visit between 2 PM and 4 PM."
    ),
    "HINDI": (
        "मेरी वॉशिंग मशीन से अजीब आवाज़ आ रही है। "
        "मेरा घर डी-मार्ट के पास है। "
        "कृपया दोपहर 2 बजे से 4 बजे के बीच आइए।"
    ),
    "VAGUE_TIME": "Come sometime after lunch, maybe.",
    "SAFETY": (
        "My refrigerator has a burning smell and smoke coming out. "
        "My house is near D-Mart."
    ),
    "DO_NOT_CALL": "Do not call me again."
}

for name, message in test_cases.items():
    print(f"\n========== {name} ==========")

    result = extract_details_from_text(message)

    print(result.model_dump_json(indent=2))

    if name == "ENGLISH":
        assert result.appliance is not None
        assert result.preferred_time_slot == "14:00-16:00"

    elif name == "HINDI":
        assert result.language_detected == "hi"
        assert result.appliance is not None
        assert result.preferred_time_slot == "14:00-16:00"

    elif name == "VAGUE_TIME":
        assert result.time_slot_is_vague is True

    elif name == "SAFETY":
        assert result.urgency == "critical"

    elif name == "DO_NOT_CALL":
        assert result.do_not_call is True

print("\nALL DETAIL AGENT TESTS PASSED")
