import os
from fastmcp import FastMCP
from googletrans import Translator
from language_mapping import language_codes

# Initialize FastMCP server
mcp = FastMCP("TranslatorService")
translator = Translator()

@mcp.tool()
def translate_text(text: str, target_language: str) -> str:
    """
    Translates text into a specified language.
    
    Args:
        text: The text to be translated.
        target_language: The full English name of the language (e.g., 'French', 'Italian').
    """
    try:
        # Standardize input (e.g., 'french' -> 'French')
        lang_name = target_language.strip().capitalize()
        dest_code = language_codes[lang_name]
        
        # Perform translation
        result = translator.translate(text, dest=dest_code)
        return result.text
    except KeyError:
        return f"Error: Language '{target_language}' is not in the supported mapping."
    except Exception as e:
        return f"Translation failed: {str(e)}"

if __name__ == "__main__":
    # FastMCP handles the SSE transport for Cloud Run
    target_port = int(os.environ.get("PORT", 8080))
    mcp.run(transport="sse", port=target_port, host="0.0.0.0")
