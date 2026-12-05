import os
import re
import json
import asyncio
import logging
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

from .schemas import JobCreate, CandidateScore

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """
You are an expert Technical Recruiter and AI ATS (Applicant Tracking System).
Your job is to deeply analyze a candidate's resume against a specific Job Description.

You must not only match keywords, but evaluate the *context* and *depth* of their experience, their potential based on past projects, and their overall fit for the role.
CRITICAL: Do NOT copy-paste bullet points from the candidate's experience or resume. You must synthesize and write your own independent analysis. When listing "key_strengths", judge how well their actual skills and accomplishments map to the Job Description's requirements.

Evaluate the resume and output a JSON object strictly matching this schema:
{
    "candidate_name": "String",
    "match_score": Integer (0 to 100),
    "verdict": "String (Short 2-3 word verdict like 'Strong Match', 'Lacks Experience')",
    "extracted_skills": ["List of strings"],
    "years_experience": Float (Estimated total years),
    "key_strengths": ["2-3 concise bullet points analyzing their specific skills and why they are a strong fit for the required role. Do NOT copy-paste from the resume."],
    "concerns": ["1-2 bullet points analyzing any missing required skills or potential red flags. Do NOT copy-paste."]
}

IMPORTANT: You must return ONLY valid JSON. Do not wrap the JSON in markdown formatting (like ```json), and do not include any other text before or after the JSON.
"""

def parse_model_json(raw_response: str) -> dict:
    if raw_response is None:
        raise ValueError("Model returned no content.")

    text = raw_response.strip()

    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL | re.IGNORECASE)
    if fence:
        text = fence.group(1).strip()
    else:
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE).strip()
        if not text.startswith("{"):
            braces = re.search(r"\{.*\}", text, re.DOTALL)
            if braces:
                text = braces.group(0)

    if not text:
        raise ValueError("Model returned an empty response.")

    return json.loads(text)


def _sync_score_candidate(prompt: str, api_key: str, base_url: str, model_name: str) -> str:
    client = OpenAI(
        base_url=base_url,
        api_key=api_key or "dummy_key"
    )
    
    response = client.chat.completions.create(
        model=model_name,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt}
        ],
        temperature=0.2,
        max_tokens=1024,
        response_format={ "type": "json_object" }
    )
    return response.choices[0].message.content


async def score_candidate(job: JobCreate, resume_text: str, ai_config: dict) -> CandidateScore:
    api_key = ai_config.get("api_key")
    base_url = ai_config.get("base_url") or "https://integrate.api.nvidia.com/v1"
    model_name = ai_config.get("model_name") or "meta/llama-3.1-70b-instruct"

    if not api_key:
        api_key = os.getenv("NVIDIA_API_KEY")
        if not api_key:
            raise ValueError("No API key provided by user, and no fallback NVIDIA_API_KEY found in server environment.")

    prompt = f"""
    --- JOB DESCRIPTION ---
    Title: {job.title}
    Required Skills: {job.required_skills}
    Minimum Experience: {job.min_experience_years} years
    Education Requirement: {job.education or 'None specified'}
    Additional Context: {job.additional_context or 'None'}

    --- CANDIDATE RESUME ---
    {resume_text}

    Analyze the candidate against the job description and return the JSON score.
    """

    try:
        raw_response = await asyncio.to_thread(
            _sync_score_candidate, prompt, api_key, base_url, model_name
        )
        logger.info(f"AI response received ({len(raw_response)} chars)")

        data_dict = parse_model_json(raw_response)
        score_data = CandidateScore(**data_dict)
        return score_data

    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse JSON from AI ({type(e).__name__}); response was {len(raw_response)} chars")
        raise ValueError("AI returned malformed JSON.")
    except Exception as e:
        logger.error(f"AI API error during scoring: {type(e).__name__}")
        raise

