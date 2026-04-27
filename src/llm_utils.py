import os
import requests
import json
from dotenv import load_dotenv

load_dotenv()

def refine_query_gemini(current_query, research_goals, api_key):
    """Refine search query using Google Gemini."""
    try:
        import google.generativeai as genai
        genai.configure(api_key=api_key)
        model = genai.GenerativeModel('gemini-1.5-flash')
        
        prompt = f"""
        You are an expert in Systematic Literature Reviews (SLR). 
        The user is trying to find academic papers for their research.
        
        Research Goals:
        {json.dumps(research_goals, indent=2)}
        
        Current Search Query:
        "{current_query}"
        
        Task: 
        1. Analyze the research goals and the current query.
        2. Suggest a "better" search query that follows boolean logic (AND, OR, NOT) and is optimized for academic databases like Semantic Scholar, Scopus, or Web of Science.
        3. The query should be comprehensive but concise.
        4. Provide ONLY the refined query string, no explanation or introductory text.
        """
        
        response = model.generate_content(prompt)
        return response.text.strip().replace('"', '')
    except Exception as e:
        return f"Error with Gemini: {str(e)}"

def refine_query_ollama(current_query, research_goals, base_url, model_name):
    """Refine search query using a local Ollama instance."""
    try:
        prompt = f"""
        You are an expert in Systematic Literature Reviews (SLR). 
        The user is trying to find academic papers for their research.
        
        Research Goals:
        {json.dumps(research_goals, indent=2)}
        
        Current Search Query:
        "{current_query}"
        
        Task: 
        1. Analyze the research goals and the current query.
        2. Suggest a "better" search query that follows boolean logic (AND, OR, NOT) and is optimized for academic databases like Semantic Scholar, Scopus, or Web of Science.
        3. The query should be comprehensive but concise.
        4. Provide ONLY the refined query string, no explanation or introductory text.
        """
        
        response = requests.post(
            f"{base_url}/api/generate",
            json={
                "model": model_name,
                "prompt": prompt,
                "stream": False
            }
        )
        response.raise_for_status()
        result = response.json()
        return result.get("response", "").strip().replace('"', '')
    except Exception as e:
        return f"Error with Ollama: {str(e)}"

def get_refined_query(settings, current_query, research_goals):
    """Main entry point for query refinement based on settings."""
    llm_type = settings.get("llm_type", "None")
    
    if llm_type == "Gemini":
        api_key = settings.get("gemini_api_key") or os.getenv("GEMINI_API_KEY")
        if not api_key:
            return "Error: Gemini API key not found."
        return refine_query_gemini(current_query, research_goals, api_key)
        
    elif llm_type == "Ollama":
        base_url = settings.get("ollama_url", "http://localhost:11434")
        model_name = settings.get("ollama_model", "llama3")
        return refine_query_ollama(current_query, research_goals, base_url, model_name)
        
    return current_query

def generate_slr_paper(settings, research_goals, scope, included_papers, ref_sort_order):
    """Generate a draft SLR paper based on research goals, scope, and included papers."""
    llm_type = settings.get("llm_type", "None")
    
    # Format included papers for the prompt
    papers_context = ""
    for idx, p in enumerate(included_papers):
        papers_context += f"{idx+1}. Title: {p.get('title')}\n"
        papers_context += f"   Authors: {', '.join(p.get('authors', []))}\n"
        papers_context += f"   Year: {p.get('year')}\n"
        papers_context += f"   Venue: {p.get('venue')}\n"
        papers_context += f"   Abstract: {p.get('abstract')[:500] if p.get('abstract') else 'N/A'}...\n\n"

    prompt = f"""
    You are an expert academic writer. Generate a comprehensive draft of a Systematic Literature Review (SLR) paper.
    
    Research Goals:
    {json.dumps(research_goals, indent=2)}
    
    Scope:
    "{scope}"
    
    Included Papers (Context):
    {papers_context}
    
    Task: Write a full SLR paper with the following sections:
    1. Title and Abstract
    2. Introduction
    3. Related Research
    4. Methodology (explain how the search and selection was done)
    5. Results (synthesize findings from the included papers)
    6. Discussion
    7. Conclusion
    8. References (APA 7th edition style)
    
    Reference Sorting:
    Please sort the References section {ref_sort_order}.
    
    Format the output in professional Markdown. Ensure all sections are detailed and use academic tone.
    """

    if llm_type == "Gemini":
        try:
            import google.generativeai as genai
            api_key = settings.get("gemini_api_key") or os.getenv("GEMINI_API_KEY")
            genai.configure(api_key=api_key)
            model = genai.GenerativeModel('gemini-1.5-flash')
            response = model.generate_content(prompt)
            return response.text.strip()
        except Exception as e:
            return f"Error with Gemini: {str(e)}"
            
    elif llm_type == "Ollama":
        try:
            base_url = settings.get("ollama_url", "http://localhost:11434")
            model_name = settings.get("ollama_model", "llama3")
            response = requests.post(
                f"{base_url}/api/generate",
                json={
                    "model": model_name,
                    "prompt": prompt,
                    "stream": False
                }
            )
            response.raise_for_status()
            result = response.json()
            return result.get("response", "").strip()
        except Exception as e:
            return f"Error with Ollama: {str(e)}"
            
    return "Please configure an LLM provider in Settings first."
