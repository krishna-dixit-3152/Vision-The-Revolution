import os
import json
from groq import Groq
from pydantic import BaseModel, Field
# # Changing the browser to the google chrome
import webbrowser
browser_path = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe"
webbrowser.register('custom_edge', None, webbrowser.BackgroundBrowser(browser_path))
# Initialize the Gemini client (picks up GEMINI_API_KEY from environment variables)
client = Groq(api_key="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")

# Define the exact schema you want back from the LLM
class CommandIntent(BaseModel):
    action: str = Field(description="The action to perform, e.g., 'open', 'search', 'navigate'")
    destination: str = Field(description="The target platform or website, e.g., 'youtube', 'linkedin', 'leetcode', 'google'")
    query: str | None = Field(default=None, description="The search term or parameter if the action is a search, otherwise null")
    website:str=Field(description="This is the website like 'https://www.youtube.com/results?search_query=Java+ArrayList+tutorials','https://www.google.com/search','https://facebook.com'")
def parse_command_with_llm(user_input: str) -> CommandIntent:
    # prompt = f"""
    # Analyze the following assistant command and extract the structured intent:
    # Command: "{user_input}"
    # """
    chat_completion = client.chat.completions.create(
    messages=[
        {
            "role": "system",
            "content": """
            You are a command parser for a desktop assistant more over using the existing websites patterns you have to provide me the corresponding website for the destination ,action , query .
            Extract three fields: action, destination,query,website link.
            Return a JSON object only.
            Example:
            {"action": "search", "destination": "youtube",
             "query": "Java ArrayList tutorials"
             ,"website":"https://www.youtube.com/results?search_query=Java+ArrayList+tutorials"}
            If there is no search term, use null for query.
            "if I say play a song like ,play resonance do provide its link with its track id 
            "website":"https://open.spotify.com/track/2NHkwSwm6C6eAX3z6xm7Uy?si=14ffaa5a69ec4ff8"
        """
        },
        {
            "role":"user",
            "content":user_input
        }
    ],
    response_format={"type": "json_object"},
    temperature=0,
    model="openai/gpt-oss-120b"
)
    content=chat_completion.choices[0].message.content
    # print(repr(content))
    
    # response.parsed will automatically be an instance of CommandIntent
    return CommandIntent.model_validate_json(content)
# print(type(parse_command_with_llm("do check youtube for apna college")))
# it=input("Enter the command")
# Test example
# print(result)
if __name__ == "__main__":
    try:
        # print(f"Action: {result.action}")
        # print(f"Destination: {result.destination}")
        # print(f"Query: {result.query}")
        # print(f"Web:{result.website}")
        # webbrowser.get('custom_edge').open(result.website)
        print("Website found")
    except Exception as e:
        print("Sorry sir url not constructable ",e)
        print("Error details:", repr(e))
# print(f"https://www.{result.destination}.com/results?{result.action}_query={result.query}")
# webbrowser.get('custom_edge').open(f"https://www.leetcode.com/results?search_query=TwoSum")
