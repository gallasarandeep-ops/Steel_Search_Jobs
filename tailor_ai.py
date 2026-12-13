#!/usr/bin/env python3
"""
Optional AI tailoring step. Runs after scraper.py only if the ANTHROPIC_API_KEY secret is set.

For the top new roles (fit >= AI_MIN_FIT, not tailored before) it asks Claude for a tailored
profile summary, three reordered CV bullets and a cover-letter opening paragraph, using ONLY the
facts in profile.json. Results are stored on the job as job["ai"] and shown in the dashboard.
Cost is roughly $0.02-0.03 per role (AI_MAX_JOBS per day, default 10).
"""
import os, json
import anthropic

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = os.environ.get("AI_MODEL", "claude-opus-5-5")
MAX_JOBS = int(os.environ.get("AI_MAX_JOBS", "10"))
MIN_FIT = int(os.environ.get("AI_MIN_FIT", "65"))

SYSTEM = """You tailor job applications for one candidate. Use ONLY the facts in the candidate profile.
Never invent experience, tools, certificates, employers, dates or grades. Keep company names, degree
titles, grades (2.2, thesis 1.3, Bachelor 8.2/10) and the 12 ppm to 7 ppm total-oxygen result exactly.
Mirror the job ad's own terminology where the candidate genuinely has the skill. Write in the language
of the job ad (German ad -> German, otherwise English). Be concise and concrete."""

SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string", "description": "3-4 sentence CV profile summary for this role"},
        "bullets": {"type": "array", "items": {"type": "string"}, "description": "3 CV bullets, strongest first, rephrased with the ad's keywords"},
        "opening": {"type": "string", "description": "Cover letter opening paragraph (3-4 sentences)"},
        "gap_note": {"type": "string", "description": "One honest sentence on the biggest gap and how to frame it"},
    },
    "required": ["summary", "bullets", "opening", "gap_note"],
    "additionalProperties": False,
}


def main():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("AI tailoring: skipped (no ANTHROPIC_API_KEY secret)")
        return
    path = os.path.join(HERE, "jobs.json")
    data = json.load(open(path, encoding="utf-8"))
    profile = json.load(open(os.path.join(HERE, "profile.json"), encoding="utf-8"))
    facts = json.dumps({k: profile[k] for k in ("skills", "bullets", "tracks")}, ensure_ascii=False)
    todo = [j for j in data["jobs"] if j["fit"] >= MIN_FIT and not j.get("ai") and not j.get("applied_role") and j.get("desc")]
    todo.sort(key=lambda j: -j["fit"])
    client = anthropic.Anthropic()
    done = 0
    for j in todo[:MAX_JOBS]:
        try:
            resp = client.beta.messages.create(
                model=MODEL,
                max_tokens=4000,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
                system=[{"type": "text", "text": SYSTEM + "\n\nCANDIDATE PROFILE (facts):\n" + facts,
                         "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": f"Job: {j['t']} at {j['co']} ({j['loc']}, {j['country']})\n\nAd text:\n{j['desc']}"}],
            )
            if resp.stop_reason == "refusal":
                continue
            text = next((b.text for b in resp.content if b.type == "text"), "")
            j["ai"] = json.loads(text)
            done += 1
        except (anthropic.APIStatusError, anthropic.APIConnectionError, json.JSONDecodeError) as e:
            print(f"AI tailoring failed for {j['id']}: {type(e).__name__}")
    data["status"]["AI tailoring"] = f"ok ({done} roles)"
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=0))
    print(f"AI tailoring: {done} roles")


if __name__ == "__main__":
    main()
