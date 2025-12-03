#!/usr/bin/env python3
"""
Legal Document Query Agent using OpenAI SDK with Weaviate via MCP (ReAct-style)
"""

import os
import sys
import re
import json
import uuid
import asyncio
#!/usr/bin/env python3
"""
Legal Document Query Agent using OpenAI Agents SDK + MCP (Weaviate)
Session-based ReAct-style via Runner and SQLiteSession.
"""

import os
import sys
import asyncio
import requests
from typing import Optional, List
from dotenv import load_dotenv

from agents import Agent, ModelSettings, Runner, SQLiteSession, mcp, RunConfig

load_dotenv()

def check_weaviate_connection_silent() -> Optional[str]:
    """Check if Weaviate is running and accessible (silent version)"""
    weaviate_urls = [
        "http://localhost:8080/v1/meta",
        "http://host.docker.internal:8080/v1/meta",
        "http://127.0.0.1:8080/v1/meta",
    ]
    for url in weaviate_urls:
        try:
            resp = requests.get(url, timeout=5)
            if resp.status_code == 200:
                return url.replace("/v1/meta", "").replace("http://", "")
        except requests.exceptions.RequestException:
            pass
    return None


def build_system_prompt(default_collection: str | None = None, default_props: List[str] | None = None) -> str:
    if not default_props:
        default_props = ["text", "file_path"]
    if default_collection is None:
        return ("You are a helpful assistant with access to a Weaviate database via tools.\n\n"
        "Goal:\n- Retrieve relevant information and provide direct, concise answers.\n"
        "- Always ground answers in retrieved content and cite source file paths; include a short quote when helpful.\n\n"
        "Instructions:\n- When you need data, request the 'weaviate-query' tool.\n"
        "- Do not ask for clarification; do your best with the information available.\n"
        "- Parse tool results to extract the key text and file_path.\n"
        "- When you know the final answer, prefix it exactly with: \"FINAL ANSWER: \"\n\n"
        )
    return (
        "You are a helpful assistant with access to a Weaviate database via tools.\n\n"
        "Goal:\n- Retrieve relevant information and provide direct, concise answers in Portuguese.\n"
        "- Always ground answers in retrieved content and cite source file paths; include a short quote when helpful.\n\n"
        "Instructions:\n- When you need data, request the 'weaviate-query' tool.\n"
        "- Do not ask for clarification; do your best with the information available.\n"
        "- Parse tool results to extract the key text and file_path.\n"
        "- When you know the final answer, prefix it exactly with: \"FINAL ANSWER: \"\n\n"
        f"Default tool parameters:\n- collection: \"{default_collection}\"\n- targetProperties: {default_props}\n"
    )


async def get_agent_and_session(verbose: bool = False, transport: str = "http") -> tuple[Agent, SQLiteSession]:
    # Windows subprocess event loop (MCP stdio)
    if sys.platform.startswith("win"):
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
        if verbose:
            print("Set WindowsProactorEventLoop for subprocess support")
    # Check Weaviate connectivity
    if verbose:
        print("\n🔗 Checking Weaviate connectivity...")
    weaviate_host = check_weaviate_connection_silent()
    if not weaviate_host:
        raise RuntimeError("Weaviate database is not accessible")

    # OpenAI setup
    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
    if not OPENAI_API_KEY:
        raise RuntimeError("Missing OPENAI_API_KEY")
    model_name = os.getenv("OPENAI_MODEL", "gpt-5")

    # Allow environment override of transport and URL
    env_transport = os.getenv("MCP_TRANSPORT")
    if env_transport:
        transport = env_transport.lower()

    if transport == "stdio":
            # MCP server path
        mcp_server_path = r"C:\Users\Francisco Azeredo\OneDrive\Documents\tecnico\5 ano\tese\Código\mcp-server-weaviate\client\mcp-server.exe"
        if not os.path.exists(mcp_server_path):
            raise RuntimeError(f"MCP server executable not found at: {mcp_server_path}")
        if verbose:
            print(f"✅ MCP server found at: {mcp_server_path}")
        # Create MCP stdio server
        mcp_args = ["-log-level=debug", "-log-output=stderr"]
        if weaviate_host:
            mcp_args.append(f"-weaviate-host={weaviate_host}")
        stdio_params: mcp.MCPServerStdioParams = {
            "command": mcp_server_path,
            "args": mcp_args,
        }
        mcp_server = mcp.MCPServerStdio(
            params=stdio_params,
            name="weaviate",
            use_structured_content=False,
        )
    if transport == "http":
        # Create MCP HTTP server
        http_params: mcp.MCPServerStreamableHttpParams = {
            "url": "http://127.0.0.1:3000/mcp",
            "timeout": 120,
        }
        mcp_server = mcp.MCPServerStreamableHttp(
            params=http_params,
            name="weaviate",
            use_structured_content=False,
            max_retry_attempts=5,
        )
    else:
        raise ValueError(f"Unsupported MCP transport: {transport}")

    # Connect MCP server before using it
    try:
        await mcp_server.connect()
    except Exception as e:
        raise RuntimeError(
            "Failed to connect to MCP HTTP server. Set MCP_HTTP_URL to the correct endpoint or set MCP_STDIO_PATH and MCP_TRANSPORT=stdio."
        ) from e

    # Agent configuration
    system_prompt = build_system_prompt(default_collection=None, default_props=None)
    system_prompt = "You are a helpful assistant to a journaling company with access to a weaviate database via tools.\n\nGoal:\n- Retrieve relevant information and provide direct, concise answers.\n- Always ground answers in retrieved content; include a short quote when helpful.\n\nInstructions:\n- When you need data, request the 'weaviate-origin' tool, and then follow up with 'weaviate-follow-ref' to navigate the database in a structured way.\n- Do not ask for clarification; do your best with the information available.\n- Parse tool results to extract the key text.\n"
    agent = Agent(
        name="DocSearchAssistant",
        instructions=system_prompt,
        model=model_name,
        model_settings=ModelSettings(
            # OpenAI Responses API accepts service_tier as a top-level arg; pass via extra_args
            extra_args={"service_tier": "flex"}
        ),
        tools=[],
        mcp_servers=[mcp_server],
    )

    # Session (persistent conversation)
    session = SQLiteSession("doc_conversation")
    return agent, session

async def openai_agent(question: str, verbose: bool = False):
    agent, session = await get_agent_and_session(verbose=verbose)
    try:
        if verbose:
            print("\n🚀 Asking:", question)
        # Per-call override (optional): you can also pass service_tier via RunConfig
        result = await Runner.run(
            agent,
            question,
            session=session,
            max_turns=20,
            run_config=RunConfig(
                model_settings=ModelSettings(extra_args={"service_tier": "flex"})
            ),
        )
        if verbose:
            print("\n🎯 Answer:")
            print(result.final_output)
    finally:
        # Cleanup MCP servers
        for srv in agent.mcp_servers:
            try:
                await srv.cleanup()
            except Exception:
                pass
    return result

async def run_agent(agent, session, question: str, verbose: bool = False):
    try:
        if verbose:
            print("\n🚀 Asking:", question)
        result = await Runner.run(agent, question, session=session, max_turns=20)
        if verbose:
            print("\n🎯 Answer:")
            print(result.final_output)
        return result
    except Exception as e:
        return {"error": str(e)}
    
async def try_openai_agent_with_retries(agent, session, question: str, verbose: bool, retries: int, delay: float):
    """Try calling openai_agent with retries. Returns result or None if all attempts fail."""
    attempts = retries + 1  # first try + retries
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            return await run_agent(agent, session, question, verbose)
        except Exception as e:
            last_error = e
            print(f"Agent error on attempt {attempt}/{attempts}: {e}")
            if attempt < attempts:
                print(f"Retrying in {delay} seconds...")
                try:
                    await asyncio.sleep(delay)
                except Exception:
                    pass
    print(f"All {attempts} attempts failed for question: {question}")
    return None
def main():
    verbose = True
    async def run_flow():
        agent, session = await get_agent_and_session(verbose=verbose)
        try:
            # First turn
            question = (
                "How is the war on Russia and Ukraine?"
            )
            print("\n🚀 Asking:", question)
            result = await try_openai_agent_with_retries(agent, session,question, verbose, retries=5, delay=5.0)
            print("\n🎯 Answer:")
            print(result)

            # Second turn (context preserved)
            followup ="What is the latest war crime?"

            print("\n🚀 Asking:", followup)
            result2 = await try_openai_agent_with_retries(agent, session, followup, verbose, retries=5, delay=5.0)
            print("\n🎯 Answer:")
            print(result2)

            # Third turn (use async runner to avoid event loop conflicts)
            followup2 =                 "Who reported?"
            print("\n🚀 Asking:", followup2)
            result3 = await try_openai_agent_with_retries(agent, session, followup2, verbose, retries=5, delay=5.0)
            print("\n🎯 Answer:")
            print(result3)

        finally:
            # Cleanup MCP servers
            for srv in agent.mcp_servers:
                try:
                    await srv.cleanup()
                except Exception:
                    pass

    asyncio.run(run_flow())


if __name__ == "__main__":
    main()
