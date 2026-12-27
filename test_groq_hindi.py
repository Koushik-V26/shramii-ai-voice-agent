from src.llm import get_chat_model
from src.schemas import ExtractedDetails

llm = get_chat_model()

if llm is None:
    raise RuntimeError("LLM initialization failed")

structured_llm = llm.with_structured_output(
    ExtractedDetails,
    method="json_schema"
)

hindi_message = """
मेरी वॉशिंग मशीन से अजीब आवाज़ आ रही है।
मेरा घर डी-मार्ट के पास है।
कृपया दोपहर 2 बजे से 4 बजे के बीच आइए।
"""

print("Hindi input received:")
print(hindi_message)

prompt = f"""
You are an expert multilingual customer information extraction assistant.

The customer message is written in Hindi using Devanagari script.
Understand and translate its meaning internally before extracting the fields.
Do not treat Hindi text as unreadable.

Extract information strictly from the customer message.
Never invent missing information.

Return:
- language_detected
- appliance
- problem
- landmark
- preferred_time_slot
- time_slot_is_vague
- availability_conflict
- do_not_call
- urgency
- urgency_keywords
- missing_fields
- notes

The language_detected value must be "hi".

Normalize the time to 14:00-16:00 if the customer clearly requests
between 2 PM and 4 PM.

Customer message:
{hindi_message}
"""

result = structured_llm.invoke(prompt)

if not isinstance(result, ExtractedDetails):
    raise TypeError("Invalid Pydantic result")

print("\nPydantic validation: PASSED")
print(result.model_dump_json(indent=2))

print("\nHindi extraction test completed.")
