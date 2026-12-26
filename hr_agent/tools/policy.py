"""search_policy and read_section: how the policy agent reads the law and the handbook.

Both add what they return to a list the caller owns, so the agent can check afterwards
that every section it cites is one it has read.
"""

import re

from pydantic import BaseModel, ConfigDict, Field

from hr_agent.rag.retrieve import get_section, search
from hr_agent.schemas import Chunk, Language, PolicySource
from hr_agent.tools.base import RequestContext, Tool

SOURCES: tuple[PolicySource, ...] = ("handbook", "labour_law", "executive_regulation")

# Taken from each source separately. In one shared list the handbook can push out the law on
# the same topic, and the agent needs both to compare them.
PER_SOURCE = 2


class SearchPolicyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(description="What to look for, as a short question in the employee's language")


class ReadSectionArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: PolicySource
    section: str = Field(description='Article number like "29", handbook section like "4.3", or "Appendix A"')
    language: Language = Field(description="Language of the employee's question")


def section_number(source: PolicySource, text: str) -> str:
    """The model may write "Art. 29 (3)" for article 29, or 4.3.1 for a part of section 4.3."""
    if source == "handbook":
        match = re.search(r"Appendix [AB]|\d+\.\d+", text)
    else:
        # "Decree-Law 33 of 2021, Art. 31" is article 31
        match = re.search(r"(?<=Art\. )\d+|(?<=Article )\d+|(?<=المادة )\d+", text) or re.search(r"\d+", text)
    return match[0] if match else text


def _for_model(section: Chunk) -> dict:
    # source and reference are spelled the way Citation wants them
    return {"source": section.source, "reference": section.reference, "title": section.title, "text": section.text}


def policy_tools(found: list[Chunk]) -> list[Tool]:
    """The policy agent's tools. Every section they return is also added to `found`."""

    def search_policy(ctx: RequestContext, args: SearchPolicyArgs) -> list[dict]:
        hits = [hit for source in SOURCES for hit in search(args.query, source, limit=PER_SOURCE)]
        found.extend(hits)
        return [_for_model(h) for h in hits]

    def read_section(ctx: RequestContext, args: ReadSectionArgs) -> dict:
        number = section_number(args.source, args.section)
        section = get_section(args.source, number, args.language)
        if section is None:
            return {"found": False, "problem": f"There is no section {number} in {args.source}."}
        found.append(section)
        return _for_model(section)

    return [
        Tool(
            name="search_policy",
            description=(
                "Searches the company handbook, the UAE labour law and its executive regulation. "
                "Returns the closest sections of each, best first, with their full text. It always "
                "returns something, so check that a section really answers the question. "
                "Search once per topic, and once more in other words if nothing fits."
            ),
            args_model=SearchPolicyArgs,
            fn=search_policy,
        ),
        Tool(
            name="read_section",
            description=(
                "Returns one article or handbook section by its number. Use it when the employee "
                "names one, or when a section you read refers to another one."
            ),
            args_model=ReadSectionArgs,
            fn=read_section,
        ),
    ]
