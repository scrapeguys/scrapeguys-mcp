"""Tool-selection evals for the ScrapeGuys server.

Evals check which tool a model picks and with which arguments; they never execute a tool, so
they run no scrape and cost no ScrapeGuys credits. They do call the model provider:

    export OPENAI_API_KEY=...        # or ANTHROPIC_API_KEY with -p anthropic
    arcade evals evals/
"""

from arcade_core import ToolCatalog
from arcade_evals import (
    BinaryCritic,
    EvalRubric,
    EvalSuite,
    ExpectedToolCall,
    tool_eval,
)

import scrapeguys
from scrapeguys import (
    check_usage,
    compare_google_hotel_prices,
    get_cheapest_room,
    get_hotel_rates,
    get_job_result,
    search_flights,
)

rubric = EvalRubric(fail_threshold=0.85, warn_threshold=0.95)

catalog = ToolCatalog()
catalog.add_module(scrapeguys)

JOB_ID = "3f6c1a2b-0d4e-4c8a-9b1f-2a3b4c5d6e7f"


@tool_eval()
def scrapeguys_eval_suite() -> EvalSuite:
    suite = EvalSuite(
        name="ScrapeGuys travel pricing",
        system_message=(
            "You are a travel pricing assistant with ScrapeGuys tools. Today is 2027-01-04. "
            "Use the tools to answer with live prices."
        ),
        catalog=catalog,
        rubric=rubric,
    )

    suite.add_case(
        name="One-way nonstop flight search",
        user_message="Find nonstop flights from Delhi (DEL) to Mumbai (BOM) on 2027-03-15.",
        expected_tool_calls=[
            ExpectedToolCall(
                func=search_flights,
                args={
                    "origin": "DEL",
                    "destination": "BOM",
                    "departure_date": "2027-03-15",
                    "max_stops": 0,
                },
            )
        ],
        critics=[
            BinaryCritic(critic_field="origin", weight=0.25),
            BinaryCritic(critic_field="destination", weight=0.25),
            BinaryCritic(critic_field="departure_date", weight=0.3),
            BinaryCritic(critic_field="max_stops", weight=0.2),
        ],
    )

    suite.add_case(
        name="Round trip on a named Indian travel site",
        user_message=(
            "What does MakeMyTrip charge for BLR to GOI, out 2027-02-10 and back 2027-02-14, "
            "two adults?"
        ),
        expected_tool_calls=[
            ExpectedToolCall(
                func=search_flights,
                args={
                    "origin": "BLR",
                    "destination": "GOI",
                    "departure_date": "2027-02-10",
                    "return_date": "2027-02-14",
                    "adults": 2,
                    "source": "makemytrip",
                },
            )
        ],
        critics=[
            BinaryCritic(critic_field="source", weight=0.3),
            BinaryCritic(critic_field="return_date", weight=0.3),
            BinaryCritic(critic_field="adults", weight=0.2),
            BinaryCritic(critic_field="departure_date", weight=0.2),
        ],
    )

    suite.add_case(
        name="Every room rate on one booking site",
        user_message=(
            "List all the room rates for The Taj Mahal Palace in Mumbai on Booking.com for "
            "2027-03-15 to 2027-03-17."
        ),
        expected_tool_calls=[
            ExpectedToolCall(
                func=get_hotel_rates,
                args={
                    "ota": "booking",
                    "hotel_name": "The Taj Mahal Palace",
                    "city": "Mumbai",
                    "check_in": "2027-03-15",
                    "check_out": "2027-03-17",
                },
            )
        ],
        critics=[
            BinaryCritic(critic_field="ota", weight=0.3),
            BinaryCritic(critic_field="city", weight=0.2),
            BinaryCritic(critic_field="check_in", weight=0.25),
            BinaryCritic(critic_field="check_out", weight=0.25),
        ],
    )

    suite.add_case(
        name="Cheapest room on one booking site",
        user_message=(
            "What's the cheapest room at The Taj Mahal Palace, Mumbai on Agoda for the night "
            "of 2027-03-15?"
        ),
        expected_tool_calls=[
            ExpectedToolCall(
                func=get_cheapest_room,
                args={
                    "ota": "agoda",
                    "hotel_name": "The Taj Mahal Palace",
                    "city": "Mumbai",
                    "check_in": "2027-03-15",
                    "check_out": "2027-03-16",
                },
            )
        ],
        critics=[
            BinaryCritic(critic_field="ota", weight=0.2),
            BinaryCritic(critic_field="check_in", weight=0.4),
            BinaryCritic(critic_field="check_out", weight=0.4),
        ],
    )

    suite.add_case(
        name="Where is a hotel cheapest across sites",
        user_message=(
            "Which booking site has the best price for Rambagh Palace in Jaipur, "
            "2027-03-15 to 2027-03-16?"
        ),
        expected_tool_calls=[
            ExpectedToolCall(
                func=compare_google_hotel_prices,
                args={
                    "hotel_name": "Rambagh Palace",
                    "city": "Jaipur",
                    "check_in": "2027-03-15",
                    "check_out": "2027-03-16",
                },
            )
        ],
        critics=[
            BinaryCritic(critic_field="city", weight=0.2),
            BinaryCritic(critic_field="check_in", weight=0.4),
            BinaryCritic(critic_field="check_out", weight=0.4),
        ],
    )

    suite.add_case(
        name="Remaining credits",
        user_message="How many ScrapeGuys credits do I have left?",
        expected_tool_calls=[ExpectedToolCall(func=check_usage, args={})],
        critics=[],
    )

    suite.add_case(
        name="Collect a job that was still running",
        user_message="Is that hotel rates job finished yet?",
        additional_messages=[
            {"role": "user", "content": "Get the rates for Rambagh Palace on Agoda."},
            {
                "role": "assistant",
                "content": (
                    f"The search is still running (job_id {JOB_ID}, job_type hotel_rates). "
                    "I can collect it in a moment."
                ),
            },
        ],
        expected_tool_calls=[
            ExpectedToolCall(
                func=get_job_result, args={"job_id": JOB_ID, "job_type": "hotel_rates"}
            )
        ],
        critics=[
            BinaryCritic(critic_field="job_id", weight=0.5),
            BinaryCritic(critic_field="job_type", weight=0.5),
        ],
    )

    return suite
