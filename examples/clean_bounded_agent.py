"""Clean -- both ceilings are explicit and visible in code review.

max_execution_time gives a hard wall-clock stop even if a tool call hangs;
max_iterations caps reasoning steps so an unconverged agent fails fast and
cheaply instead of silently draining budget."""

from langchain.agents import AgentExecutor, create_react_agent
from langchain_openai import ChatOpenAI

llm = ChatOpenAI(model="gpt-4o")
agent = create_react_agent(llm, tools, prompt)

executor = AgentExecutor(
    agent=agent,
    tools=tools,
    max_iterations=8,
    max_execution_time=45.0,
    verbose=True,
)


def handle_ticket(ticket_text: str) -> str:
    return executor.invoke({"input": ticket_text})["output"]
