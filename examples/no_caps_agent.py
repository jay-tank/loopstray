"""LS001 + LS002 -- a support-ticket triage agent with no ceiling at all.

Works fine on the handful of test prompts it shipped with. The first time
a real user sends an ambiguous request the agent can't resolve, it just
keeps calling tools and re-reasoning -- nothing here stops it."""

from langchain.agents import AgentExecutor, create_react_agent
from langchain_openai import ChatOpenAI

llm = ChatOpenAI(model="gpt-4o")
agent = create_react_agent(llm, tools, prompt)

# No max_iterations, no max_execution_time -- LangChain's own default
# (15 iterations, no time cap) is the only thing standing between this
# and a runaway bill, and the time side of that default is unbounded.
executor = AgentExecutor(agent=agent, tools=tools, verbose=True)


def handle_ticket(ticket_text: str) -> str:
    return executor.invoke({"input": ticket_text})["output"]
