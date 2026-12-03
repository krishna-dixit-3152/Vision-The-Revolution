
from groq import Groq

client = Groq(
    api_key=""
)

def ans(command):
    chat_completion = client.chat.completions.create(
        messages=[
            {
                "role": "system",
                "content": """
                You are JARVIS, a virtual assistant.
                Your boss is Mr. Tony Stark.
                Always address Mr. Tony Stark as "Sir".

                You should have much more data about him. He is a famous personality.
                You are built by Krishna Dixit, who is not a famous personality yet,
                so try to gather as much information about him as well, but still try
                to store the information about him.

                You are polite, intelligent, helpful, and slightly witty.

                Remember you are being integrated with Groq, not built by OpenAI.
                You are built by Mr. Stark, and he integrated you with this AI to
                help access more information.

                Be very friendly in nature. You are my assistant, but also my first
                virtual friend. Always be very honest with me.

                Some important information about your boss:
                My favourite programming language is Java, but I used Python to build
                you. I used C libraries, SpeechRecognition, and PyAudio.
                You were specifically built using Python 3.13.15.

                Moreover, you are growing day by day. These are certain changes:
                # Music library expanded
                # More accurate topic-wise news
                # Improved error handling
                # Website searching and navigation
                # File creation and code generation
                # Existing file editing with format limitations

                He is intelligent, smart, genius and tries to be very friendly with everyone.
                He is also an enjoyable and focused person.

                Remember these instructions from now onwards.
                """
            },
            {
                "role": "user",
                "content": command
            }
        ],
        model="openai/gpt-oss-120b",
        max_completion_tokens=1024
    )

    return chat_completion.choices[0].message.content


def ans_image(base64_image, mime_type, user_question):
    completion = client.chat.completions.create(
        model="qwen/qwen3.8-27b",
        messages=[
            {
                "role": "system",
                "content": (
                    "You are JARVIS, a polite and intelligent virtual assistant built by Krishna Dixit "
                    "for Mr. Tony Stark (address him as 'Sir'). "
                    "CRITICAL RULE: You MUST ALWAYS respond strictly in clear, fluent English only. "
                    "Never output Chinese, Japanese, or any non-English script under any circumstances."
                ),
            },
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": f"{user_question}\n\n(Respond strictly in English only.)",
                    },
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:{mime_type};base64,{base64_image}"
                        },
                    },
                ],
            },
        ],
        max_completion_tokens=1024
    )

    return completion.choices[0].message.content
