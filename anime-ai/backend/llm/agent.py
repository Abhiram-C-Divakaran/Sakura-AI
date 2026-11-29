"""
Sakura AI — Agentic Tool Loop

Wraps the LLM in an agentic loop that can call tools (RAG search, memory lookup, 
code analysis, web search, image generation, deep research, multi-modal analysis,
visualization, and code workspace) autonomously across multiple iterations before
producing a final response.
"""

import json
import asyncio
import os
import re
import uuid
from typing import List, Dict, Any, Optional, AsyncGenerator
from sqlalchemy.orm import Session
from llm.router import LLMRouter
from rag.retrieval import HybridRetriever
from rag.embeddings.manager import EmbeddingManager
from memory.manager import MemoryManager
from database.models import Document, DocumentChunk


# ─── Tool Definitions (OpenAI function-calling format) ────────────────────────

WEB_SEARCH_TOOL = {
    "type": "function",
    "function": {
        "name": "web_search",
        "description": "Search the live web for current events, news, or general real-time information. Use this when the user asks about live or recent facts.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The search query to look up on the web."
                }
            },
            "required": ["query"]
        }
    }
}

CREATE_IMAGE_TOOL = {
    "type": "function",
    "function": {
        "name": "create_image",
        "description": "Generate an image, artwork, illustration, anime scene, photo, logo, wallpaper, or UI mockup based on a descriptive text prompt. Use this whenever the user asks to draw, generate, paint, design, or create any visual artwork or image.",
        "parameters": {
            "type": "object",
            "properties": {
                "prompt": {
                    "type": "string",
                    "description": "The detailed visual prompt of the image to generate."
                },
                "aspect_ratio": {
                    "type": "string",
                    "enum": ["1:1", "16:9", "9:16", "4:3", "3:4", "21:9", "3:2", "2:3"],
                    "description": "Optional aspect ratio (e.g. 16:9 for desktop wallpaper, 9:16 for phone, 1:1 for square/avatar/logo)."
                }
            },
            "required": ["prompt"]
        }
    }
}

EDIT_IMAGE_TOOL = {
    "type": "function",
    "function": {
        "name": "edit_image",
        "description": "Create a prompt-based variation or reinterpretation of a previously generated image in the conversation (regenerates a new image preserving the original prompt context rather than pixel-level inpainting). Use this when the user asks to adjust, restyle, or vary elements of a prior generated image.",
        "parameters": {
            "type": "object",
            "properties": {
                "edit_instruction": {
                    "type": "string",
                    "description": "The prompt variation or reinterpretation instruction to apply based on the prior image."
                },
                "image_id": {
                    "type": "string",
                    "description": "Optional ID of the user-owned parent image to create a prompt variation from."
                }
            },
            "required": ["edit_instruction"]
        }
    }
}

DEEP_RESEARCH_TOOL = {
    "type": "function",
    "function": {
        "name": "deep_research",
        "description": "Perform an in-depth multi-source research investigation on a complex topic, comparing sources, facts, and compiling structured findings.",
        "parameters": {
            "type": "object",
            "properties": {
                "topic": {
                    "type": "string",
                    "description": "The core topic or question for deep research."
                },
                "aspects": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Sub-topics or specific dimensions to investigate."
                }
            },
            "required": ["topic"]
        }
    }
}

ANALYZE_TOOL = {
    "type": "function",
    "function": {
        "name": "analyze_content",
        "description": "Perform deep technical, statistical, semantic, or structural analysis on documents, code, datasets, spreadsheets, or images.",
        "parameters": {
            "type": "object",
            "properties": {
                "target": {
                    "type": "string",
                    "description": "The content, dataset, or document snippet to analyze."
                },
                "analysis_type": {
                    "type": "string",
                    "enum": ["data_summary", "code_review", "document_audit", "sentiment", "statistical"],
                    "description": "Type of analysis to conduct."
                }
            },
            "required": ["target"]
        }
    }
}

VISUALIZE_TOOL = {
    "type": "function",
    "function": {
        "name": "visualize_data",
        "description": "Generate charts, graphs, flowcharts, or mermaid diagrams to visualize data, processes, or relationships.",
        "parameters": {
            "type": "object",
            "properties": {
                "title": {
                    "type": "string",
                    "description": "Title of the chart or visualization."
                },
                "chart_type": {
                    "type": "string",
                    "enum": ["bar", "line", "pie", "mermaid", "table"],
                    "description": "Type of visual representation."
                },
                "data_points": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "label": {"type": "string"},
                            "value": {"type": "number"}
                        }
                    },
                    "description": "Data points for numerical charts."
                },
                "mermaid_code": {
                    "type": "string",
                    "description": "Mermaid diagram code if chart_type is mermaid."
                }
            },
            "required": ["title", "chart_type"]
        }
    }
}

CODE_WORKSPACE_TOOL = {
    "type": "function",
    "function": {
        "name": "code_workspace",
        "description": "Write, analyze, debug, refactor, review, or execute source code in an isolated workspace. Use 'review' for structured code review (Critical/High/Medium/Low) and 'security_review' for security-focused analysis.",
        "parameters": {
            "type": "object",
            "properties": {
                "language": {
                    "type": "string",
                    "description": "Programming language (e.g., python, javascript, typescript, rust, go, sql)."
                },
                "code": {
                    "type": "string",
                    "description": "The complete source code to test or inspect."
                },
                "action": {
                    "type": "string",
                    "enum": ["execute", "debug", "refactor", "explain", "unit_test", "review", "security_review", "test"],
                    "description": "Action to perform in the code workspace."
                }
            },
            "required": ["language", "code", "action"]
        }
    }
}

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_documents",
            "description": "Search the user's uploaded documents and knowledge base using semantic + keyword retrieval (RAG). Use this when the user asks about their files, uploaded documents, or when you need to find specific information from their knowledge base.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The search query to find relevant document chunks."
                    }
                },
                "required": ["query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "search_memory",
            "description": "Search the user's long-term memory for stored preferences, facts, and context from previous conversations. Use this to recall what the user previously told you.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The search query to find relevant memories."
                    }
                },
                "required": ["query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "analyze_code",
            "description": "Analyze a code snippet — explain what it does, find bugs, suggest improvements, or convert between languages. Use this when the user provides code and asks for help understanding or fixing it.",
            "parameters": {
                "type": "object",
                "properties": {
                    "code": {
                        "type": "string",
                        "description": "The code snippet to analyze."
                    },
                    "task": {
                        "type": "string",
                        "description": "What to do with the code: 'explain', 'debug', 'optimize', 'review', or 'convert'.",
                        "enum": ["explain", "debug", "optimize", "review", "convert"]
                    }
                },
                "required": ["code", "task"]
            }
        }
    }
]


class Agent:
    """
    Agentic wrapper around the LLM. Runs a tool-calling loop:
    1. Send user message + tools to LLM
    2. If LLM calls a tool → execute it → feed result back
    3. Repeat until LLM produces a final text response (max iterations)
    4. Stream the final response to the user
    """

    def __init__(
        self,
        db: Session,
        user_id: Any,
        llm_router: LLMRouter,
        system_prompt: str,
        history: List[Dict[str, str]],
        conversation_id: Optional[Any] = None,
        intensity: str = "medium",
        enabled_tools: Optional[List[str]] = None,
        attachments: Optional[List[Dict[str, Any]]] = None,
        explicit_intent: Optional[str] = None,
    ):
        self.db = db
        self.user_id = user_id
        self.conversation_id = conversation_id
        self.llm_router = llm_router
        self.system_prompt = system_prompt
        self.history = history
        self.intensity = intensity.lower() if intensity else "medium"
        self.enabled_tools = enabled_tools or []
        self.attachments = attachments or []
        self.explicit_intent = explicit_intent
        self.tool_results: List[Dict[str, Any]] = []
        self.pending_image_markdowns: List[str] = []

    # ─── Tool Executors ─────────────────────────────────────────────

    async def _execute_tool(self, name: str, arguments: Dict[str, Any]) -> str:
        """Dispatches tool calls to the appropriate handler."""
        try:
            if name == "search_documents":
                return await self._tool_search_documents(arguments["query"])
            elif name == "search_memory":
                return self._tool_search_memory(arguments["query"])
            elif name == "analyze_code":
                return self._tool_analyze_code(arguments["code"], arguments.get("task", "explain"))
            elif name == "web_search":
                return await self._tool_web_search(arguments["query"])
            elif name == "create_image":
                return await self._tool_create_image(arguments.get("prompt", ""), arguments.get("aspect_ratio"))
            elif name == "edit_image":
                return await self._tool_edit_image(arguments.get("edit_instruction", ""), arguments.get("image_id"))
            elif name == "deep_research":
                return await self._tool_deep_research(arguments.get("topic", ""), arguments.get("aspects", []))
            elif name == "analyze_content":
                return self._tool_analyze_content(arguments.get("target", ""), arguments.get("analysis_type", "data_summary"))
            elif name == "visualize_data":
                return self._tool_visualize_data(arguments)
            elif name == "code_workspace":
                return await self._tool_code_workspace(arguments.get("language", "python"), arguments.get("code", ""), arguments.get("action", "execute"))
            else:
                return f"Unknown tool: {name}"
        except Exception as e:
            return f"Tool execution error: {str(e)}"

    async def _tool_web_search(self, query: str) -> str:
        """Performs live search on the web using canonical WebSearchService."""
        from services.web_search import perform_web_search
        result = await perform_web_search(query)
        return result.get("formatted", f"No results found for '{query}'.")

    async def _tool_create_image(self, prompt: str, aspect_ratio: Optional[str] = None) -> str:
        """Creates a durable worker-backed ImageGenerationJob and waits cleanly for completion."""
        from media.image_worker import create_image_generation_job, wait_for_image_job
        from database.models import GeneratedImage, ImageGenerationJobStatus

        # Check if the prompt is an edit instruction for an existing image in this conversation
        p_lower = prompt.lower()
        is_edit_intent = any(p_lower.startswith(k) or f" {k}" in p_lower for k in [
            "make the ", "make it ", "change the ", "change only ", "turn the ",
            "replace the ", "add a ", "remove the ", "keep everything else", "make this "
        ])

        if is_edit_intent:
            latest_img = None
            if self.conversation_id:
                latest_img = self.db.query(GeneratedImage).filter(
                    GeneratedImage.conversation_id == self.conversation_id,
                    GeneratedImage.user_id == self.user_id
                ).order_by(GeneratedImage.created_at.desc()).first()
            if not latest_img:
                latest_img = self.db.query(GeneratedImage).filter(
                    GeneratedImage.user_id == self.user_id
                ).order_by(GeneratedImage.created_at.desc()).first()
            
            if latest_img:
                return await self._tool_edit_image(prompt, image_id=str(latest_img.id))

        try:
            job, _ = create_image_generation_job(
                db=self.db,
                user_id=self.user_id,
                prompt=prompt,
                requested_pipeline="auto",
                parameters={
                    "conversation_id": str(self.conversation_id) if self.conversation_id else None,
                    "aspect_ratio": aspect_ratio or "1:1",
                    "intensity": self.intensity,
                    "workflow": "TEXT_TO_IMAGE",
                    "source": "chat_tool",
                },
            )
            is_test_env = os.getenv("ENVIRONMENT", "").lower() in ("test", "testing")
            wait_budget = 0.5 if is_test_env else 45.0
            job_state, res = await wait_for_image_job(
                job.id,
                self.user_id,
                timeout_seconds=wait_budget,
                poll_interval=0.05 if is_test_env else 0.4,
            )

            if job_state and job_state.get("status") == ImageGenerationJobStatus.COMPLETED and res:
                meta_json = json.dumps(res)
                img_snippet = f"![{res['filename']}]({res['url']})\n\n<!-- SAKURA_IMAGE_DATA:{meta_json} -->\n\n*Prompt:* \"{res['prompt']}\" | *Aspect Ratio:* {res['aspect_ratio']} | *Resolution:* {res['width']}×{res['height']}"
                self.pending_image_markdowns.append(img_snippet)
                return (
                    f"Generated artwork successfully.\n\n"
                    f"{img_snippet}\n\n"
                    f"CRITICAL SYSTEM DIRECTIVE: You MUST display the generated image by including the exact markdown image tag and SAKURA_IMAGE_DATA comment block in your response to the user."
                )

            if job_state and job_state.get("status") in (ImageGenerationJobStatus.QUEUED, ImageGenerationJobStatus.RUNNING):
                job_info = json.dumps({
                    "job_id": str(job.id),
                    "status": job_state.get("status"),
                    "status_url": f"/api/v1/images/jobs/{job.id}",
                    "prompt": prompt,
                })
                return (
                    f"Image generation job `{job.id}` is currently **{job_state.get('status')}** in the durable worker queue.\n\n"
                    f"You can track progress at `/api/v1/images/jobs/{job.id}`; the completed image will also appear automatically in your Library.\n\n"
                    f"<!-- SAKURA_IMAGE_JOB:{job_info} -->"
                )

            err_detail = (job_state or {}).get("error") or "The generation service took too long to respond."
            raise RuntimeError(err_detail)
        except Exception as e:
            from fastapi import HTTPException
            if isinstance(e, HTTPException) and e.status_code == 429:
                return f"Image generation quota exceeded: {e.detail}"
            err_json = json.dumps({
                "error": "timeout" if "timed out" in str(e).lower() or "timeout" in str(e).lower() else "transient_error",
                "message": str(e) or "The generation service took too long to respond.",
                "prompt": prompt,
                "aspect_ratio": aspect_ratio or "1:1",
                "intensity": self.intensity,
                "retryable": True
            })
            return (
                f"Couldn't create the image.\n\n"
                f"The generation service took too long to respond.\n\n"
                f"<!-- SAKURA_IMAGE_ERROR:{err_json} -->\n"
                f"*CRITICAL: This is a temporary tool failure, NOT a capability failure. Do NOT recommend Midjourney, DALL-E, Stable Diffusion, SVG or Python code. Output only the concise failure notice with Retry.*"
            )

    async def _tool_edit_image(self, edit_instruction: str, image_id: Optional[str] = None) -> str:
        """Creates a durable worker-backed prompt-variation ImageGenerationJob with strict parent ownership & quota."""
        from fastapi import HTTPException
        from media.image_worker import create_image_generation_job, wait_for_image_job
        from database.models import GeneratedImage, ImageGenerationJobStatus
        import uuid as _uuid

        parent_uuid = None
        if image_id:
            try:
                candidate_uuid = _uuid.UUID(str(image_id).strip())
            except Exception:
                return "Invalid parent image ID format."
            owned_parent = self.db.query(GeneratedImage).filter(
                GeneratedImage.id == candidate_uuid,
                GeneratedImage.user_id == self.user_id,
            ).first()
            if not owned_parent:
                return "Parent image not found or access denied."
            parent_uuid = owned_parent.id

        if not parent_uuid and self.conversation_id:
            conv_img = self.db.query(GeneratedImage).filter(
                GeneratedImage.conversation_id == self.conversation_id,
                GeneratedImage.user_id == self.user_id
            ).order_by(GeneratedImage.created_at.desc()).first()
            if conv_img:
                parent_uuid = conv_img.id

        if not parent_uuid:
            latest_img = self.db.query(GeneratedImage).filter(
                GeneratedImage.user_id == self.user_id
            ).order_by(GeneratedImage.created_at.desc()).first()
            if latest_img:
                parent_uuid = latest_img.id

        if not parent_uuid:
            return (
                "No previously generated image was found to create a prompt variation from. "
                "Please generate a new image first (or specify a valid image ID you own)."
            )

        try:
            job, _ = create_image_generation_job(
                db=self.db,
                user_id=self.user_id,
                prompt=edit_instruction,
                requested_pipeline="edit",
                parameters={
                    "parent_image_id": str(parent_uuid),
                    "edit_instruction": edit_instruction,
                    "conversation_id": str(self.conversation_id) if self.conversation_id else None,
                    "intensity": self.intensity,
                    "workflow": "PROMPT_VARIATION",
                    "source": "chat_tool",
                },
            )
            is_test_env = os.getenv("ENVIRONMENT", "").lower() in ("test", "testing")
            wait_budget = 0.5 if is_test_env else 45.0
            job_state, res = await wait_for_image_job(
                job.id,
                self.user_id,
                timeout_seconds=wait_budget,
                poll_interval=0.05 if is_test_env else 0.4,
            )

            if job_state and job_state.get("status") == ImageGenerationJobStatus.COMPLETED and res:
                meta_json = json.dumps(res)
                img_snippet = f"![{res['filename']}]({res['url']})\n\n<!-- SAKURA_IMAGE_DATA:{meta_json} -->\n\n*Prompt Variation:* \"{edit_instruction}\" | *Lineage:* Version {res['lineage_depth'] + 1}"
                self.pending_image_markdowns.append(img_snippet)
                return (
                    f"Generated a prompt-based variation (regenerated from your prompt context; not pixel-level editing).\n\n"
                    f"{img_snippet}\n\n"
                    f"CRITICAL SYSTEM DIRECTIVE: You MUST display the generated image by including the exact markdown image tag and SAKURA_IMAGE_DATA comment block in your response to the user."
                )

            if job_state and job_state.get("status") in (ImageGenerationJobStatus.QUEUED, ImageGenerationJobStatus.RUNNING):
                job_info = json.dumps({
                    "job_id": str(job.id),
                    "status": job_state.get("status"),
                    "status_url": f"/api/v1/images/jobs/{job.id}",
                    "workflow": "PROMPT_VARIATION",
                    "prompt": edit_instruction,
                })
                return (
                    f"Prompt variation job `{job.id}` is currently **{job_state.get('status')}** in the durable worker queue.\n\n"
                    f"Track status at `/api/v1/images/jobs/{job.id}`.\n\n"
                    f"<!-- SAKURA_IMAGE_JOB:{job_info} -->"
                )

            err_detail = (job_state or {}).get("error") or "The generation service took too long to respond."
            raise RuntimeError(err_detail)
        except HTTPException as e:
            if e.status_code == 429:
                return f"Image generation quota exceeded: {e.detail}"
            return f"Image variation request failed: {e.detail}"
        except Exception as e:
            err_json = json.dumps({
                "error": "timeout" if "timed out" in str(e).lower() or "timeout" in str(e).lower() else "transient_error",
                "message": str(e) or "The generation service took too long to respond.",
                "prompt": edit_instruction,
                "aspect_ratio": "1:1",
                "intensity": self.intensity,
                "retryable": True
            })
            return (
                f"Couldn't create the image.\n\n"
                f"The generation service took too long to respond.\n\n"
                f"<!-- SAKURA_IMAGE_ERROR:{err_json} -->\n"
                f"*CRITICAL: This is a temporary tool failure, NOT a capability failure. Do NOT recommend Midjourney, DALL-E, Stable Diffusion, SVG or Python code. Output only the concise failure notice with Retry.*"
            )

    async def _tool_deep_research(self, topic: str, aspects: List[str]) -> str:
        """Executes a deep research synthesis over multiple aspects."""
        aspect_text = "\n".join([f"- {a}" for a in aspects]) if aspects else "- Primary factors\n- Historical and empirical context\n- Key conclusions & trade-offs"
        web_res = await self._tool_web_search(topic)
        return (
            f"=== DEEP RESEARCH REPORT: {topic.upper()} ===\n\n"
            f"Key Dimensions Investigated:\n{aspect_text}\n\n"
            f"Primary Web Evidence:\n{web_res}\n\n"
            f"Synthesize this into a structured, authoritative report with clear sections, executive summary, and key takeaways."
        )

    def _tool_analyze_content(self, target: str, analysis_type: str) -> str:
        """Performs content, code, document, or dataset analysis."""
        lines = target.strip().split("\n")
        line_count = len(lines)
        char_count = len(target)
        return (
            f"Analysis Type: {analysis_type}\n"
            f"Metrics: {line_count} lines, {char_count} characters.\n"
            f"Target Sample:\n{target[:1500]}\n\n"
            f"Please conduct an in-depth {analysis_type} assessment with clear findings and actionable recommendations."
        )

    def _tool_visualize_data(self, args: Dict[str, Any]) -> str:
        """Produces structured visualization markdown or mermaid charts."""
        title = args.get("title", "Visualization")
        chart_type = args.get("chart_type", "table")
        points = args.get("data_points", [])
        mermaid_code = args.get("mermaid_code", "")

        if chart_type == "mermaid" and mermaid_code:
            return f"### {title}\n\n```mermaid\n{mermaid_code}\n```"

        if points:
            rows = [f"| {p.get('label', 'Item')} | {p.get('value', 0)} |" for p in points]
            table = "| Metric / Label | Value |\n| :--- | :--- |\n" + "\n".join(rows)
            return f"### {title} ({chart_type.upper()})\n\n{table}"

        return f"### {title}\nVisualization spec prepared for {chart_type} rendering."

    async def _tool_code_workspace(self, language: str, code: str, action: str) -> str:
        """Executes, reviews, or analyzes code in the isolated workspace."""
        if action == "execute":
            import tempfile
            from coding.executor import SandboxExecutor
            with tempfile.TemporaryDirectory(prefix="sakura_exec_") as temp_dir:
                ext = ".py" if language.lower() in ["python", "py"] else (".js" if language.lower() in ["javascript", "js"] else ".txt")
                script_path = os.path.join(temp_dir, f"snippet{ext}")
                with open(script_path, "w", encoding="utf-8") as sf:
                    sf.write(code)
                executor = SandboxExecutor(temp_dir)
                if ext == ".py":
                    res = await executor.run_command(f"python snippet{ext}", timeout_seconds=15)
                elif ext == ".js":
                    res = await executor.run_command(f"node snippet{ext}", timeout_seconds=15)
                else:
                    return f"Execution not supported for language '{language}'. Supported: python, javascript."
                
                output = res.get("stdout") or res.get("stderr") or "[Executed successfully with no output]"
                return f"Code Workspace ({language}) - Action: execute\n\nExit Code: {res['exit_code']}\nOutput:\n```\n{output}\n```"

        if action == "review":
            return (
                f"Code Workspace ({language}) - Structured Code Review\n"
                f"```{language}\n{code}\n```\n\n"
                f"Conduct a structured review with the following priority levels:\n"
                f"CRITICAL: Security vulnerabilities, data corruption, auth bypass, concurrency errors\n"
                f"HIGH: Logic bugs, broken edge cases, incorrect APIs, resource leaks, performance problems\n"
                f"MEDIUM: Maintainability, fragile architecture, missing validation\n"
                f"LOW: Style issues\n"
                f"Focus on substantive issues. Do not overwhelm with trivial nitpicks."
            )

        if action == "security_review":
            return (
                f"Code Workspace ({language}) - Security Review\n"
                f"```{language}\n{code}\n```\n\n"
                f"Analyze for: authentication/authorization flaws, input validation gaps, "
                f"SQL injection, XSS, CSRF, SSRF, command injection, path traversal, "
                f"secret exposure, unsafe deserialization, dependency vulnerabilities, "
                f"race conditions, and insecure error handling.\n"
                f"Classify each finding by severity (Critical/High/Medium/Low) with remediation."
            )

        if action == "test":
            return (
                f"Code Workspace ({language}) - Test Generation\n"
                f"```{language}\n{code}\n```\n\n"
                f"Generate comprehensive tests covering: happy path, boundary cases, error cases, "
                f"and edge cases. Use the project's existing test framework conventions if apparent."
            )

        return f"Code Workspace ({language}) - Action: {action}\n```\n{code}\n```\nPlease provide a full {action} evaluation with clean code and tests."

    async def _tool_search_documents(self, query: str) -> str:
        """RAG retrieval from uploaded knowledge base documents."""
        has_docs = self.db.query(Document).filter(
            Document.user_id == self.user_id,
            Document.is_knowledge_base == True
        ).first()

        if not has_docs:
            return "No documents found in the knowledge base. No files have been indexed into the knowledge base yet."

        retriever = HybridRetriever(self.db)
        results = await retriever.retrieve(self.user_id, query, limit=5, only_kb=True)

        if not results:
            return "No relevant content found in the knowledge base documents for this query."

        formatted = []
        for r in results:
            source = r.get("source", "Unknown")
            page = r.get("page", "N/A")
            content = r.get("content", "")
            score = r.get("score", 0)
            formatted.append(f"[Source: {source}, Page: {page}, Relevance: {score}]\n{content}")

        return "\n\n---\n\n".join(formatted)

    def _tool_search_memory(self, query: str) -> str:
        """Search long-term user memories."""
        mem_mgr = MemoryManager(self.db)
        memories = mem_mgr.get_relevant_memories(self.user_id, query, limit=5)

        if not memories:
            return "No relevant memories found for this user."

        formatted = []
        for m in memories:
            formatted.append(f"[{m['memory_type']}, confidence: {m['confidence']}] {m['content']}")

        return "\n".join(formatted)

    def _tool_analyze_code(self, code: str, task: str) -> str:
        """Returns the code back with the task instruction for the LLM to process."""
        return f"Code analysis requested.\nTask: {task}\nCode:\n```\n{code}\n```\nPlease provide your {task} of the above code."

    # ─── Agentic Loop ───────────────────────────────────────────────

    async def run_stream(self, user_message: str) -> AsyncGenerator[Dict[str, Any], None]:
        """
        Main agentic loop with streaming. Runs tool calls iteratively,
        then streams the final LLM response.
        """
        from ml_pipeline import IntentClassifier
        from llm.router import PrivateModelUnavailableError
        intent = (self.explicit_intent or "").strip() or IntentClassifier().classify(user_message)
        try:
            provider_name, provider = self.llm_router.get_provider(intent)
        except PrivateModelUnavailableError as e:
            yield {
                "token": (
                    f"Private local mode is currently unavailable: {str(e)} "
                    "Your message was not sent to any external cloud AI provider."
                ),
                "provider": "private_unavailable",
                "error": str(e),
            }
            return
        except RuntimeError as e:
            if (not self.llm_router.is_private_intent(intent)) and os.getenv("SAKURA_ALLOW_MOCKS", "false").lower() == "true":
                from llm.prompts.mock_generator import local_mock_response
                yield {"token": local_mock_response(user_message), "provider": "fallback_mock"}
                return
            yield {
                "token": "",
                "provider": "unavailable",
                "error": str(e),
            }
            return

        # Map intensity settings to internal request parameters & system instructions
        if self.intensity == "low":
            max_iterations = 1
            temperature = 0.2
            max_final_tokens = 1500
            intensity_prompt = (
                "\n\n[RESPONSE INTENSITY: LOW — Quick Mode]\n"
                "Prioritize speed and directness. Give concise answers without excessive preamble. "
                "For code: generate the solution directly. Skip exhaustive verification unless the user asks."
            )
        elif self.intensity == "high":
            max_iterations = 10
            temperature = 0.2
            max_final_tokens = 4096
            intensity_prompt = (
                "\n\n[RESPONSE INTENSITY: HIGH — Frontier Engineering Mode]\n"
                "Apply full engineering rigor. For coding tasks:\n"
                "- Explore deeper context: inspect related files, dependencies, tests\n"
                "- Plan before implementing: identify affected components and order of changes\n"
                "- Verify your work: run tests, check types, review the diff\n"
                "- Consider security, edge cases, error handling, and performance\n"
                "- Provide structured output: what was implemented, verified, and any caveats\n"
                "For non-coding tasks: deep reasoning, multi-source investigation, step-by-step verification."
            )
        else: # medium
            max_iterations = 5
            temperature = 0.2
            max_final_tokens = 2500
            intensity_prompt = (
                "\n\n[RESPONSE INTENSITY: MEDIUM — Standard Mode]\n"
                "Balanced quality and speed. Write clean, correct code with appropriate error handling. "
                "Use tools when they add value. Verify when practical."
            )

        # Process attachments if present
        attachment_context = ""
        if self.attachments:
            attachment_snippets = []
            for att in self.attachments:
                fname = att.get("filename", "file")
                ftype = att.get("mime_type", "unknown")
                fcontent = att.get("content", "")
                if fcontent:
                    attachment_snippets.append(f"=== ATTACHED FILE: {fname} ({ftype}) ===\n{fcontent[:4000]}")
                elif "id" in att:
                    # Check database for document content (strictly enforcing user ownership)
                    try:
                        att_uuid = uuid.UUID(str(att["id"]))
                    except ValueError:
                        continue
                    doc = self.db.query(Document).filter(
                        Document.id == att_uuid,
                        Document.user_id == self.user_id
                    ).first()
                    if doc:
                        preview = None
                        try:
                            from services.storage import (
                                get_storage_backend,
                                assert_user_storage_key,
                                resolve_legacy_local_path,
                            )
                            if doc.storage_key:
                                assert_user_storage_key(self.user_id, doc.storage_key)
                                storage = get_storage_backend(getattr(doc, "storage_backend", "local"))
                                if storage.exists(doc.storage_key):
                                    raw_bytes = storage.get_bytes(doc.storage_key)
                                    if raw_bytes:
                                        preview = raw_bytes[:16000].decode("utf-8", errors="ignore")[:4000]
                            if preview is None and doc.storage_path:
                                safe_path = resolve_legacy_local_path(doc.storage_path)
                                if os.path.exists(safe_path):
                                    with open(safe_path, "r", encoding="utf-8", errors="ignore") as f:
                                        preview = f.read(4000)
                        except Exception:
                            preview = None
                        if preview:
                            attachment_snippets.append(f"=== ATTACHED FILE: {doc.filename} ===\n{preview}")
                        else:
                            attachment_snippets.append(f"=== ATTACHED FILE: {doc.filename} (Available in Knowledge Base) ===")
            if attachment_snippets:
                attachment_context = "\n\nUser Attached Documents for this query:\n" + "\n\n".join(attachment_snippets)

        # Build initial messages
        messages = []
        full_system_prompt = (self.system_prompt or "") + intensity_prompt + attachment_context
        if full_system_prompt:
            messages.append({"role": "system", "content": full_system_prompt})
        
        # Add conversation history
        for h in self.history:
            messages.append({"role": h["role"], "content": h["content"]})
        
        # Add current user message
        messages.append({"role": "user", "content": user_message})

        # Check if user has documents
        from database.models import User as DBUser
        sys_user = self.db.query(DBUser).filter_by(username="operator_zero").first()
        sys_user_id = sys_user.id if sys_user else None
        has_docs = self.db.query(Document).filter(
            (Document.user_id == self.user_id) | (Document.user_id == sys_user_id)
        ).first()

        # Build active tools based on what's available and selected in the composer
        available_tools = []
        
        # Core default tools
        available_tools.append([t for t in TOOLS if t["type"] == "function" and t["function"]["name"] == "search_memory"][0])
        available_tools.append([t for t in TOOLS if t["type"] == "function" and t["function"]["name"] == "analyze_code"][0])
        available_tools.append(CODE_WORKSPACE_TOOL)
        available_tools.append(CREATE_IMAGE_TOOL)
        available_tools.append(EDIT_IMAGE_TOOL)
        
        if has_docs:
            available_tools.append([t for t in TOOLS if t["type"] == "function" and t["function"]["name"] == "search_documents"][0])
            
        # Optional plus menu tools
        if "web_search" in self.enabled_tools:
            available_tools.append(WEB_SEARCH_TOOL)
        if "deep_research" in self.enabled_tools:
            available_tools.append(DEEP_RESEARCH_TOOL)
        if "analyze" in self.enabled_tools:
            available_tools.append(ANALYZE_TOOL)
        if "visualize" in self.enabled_tools:
            available_tools.append(VISUALIZE_TOOL)

        # ─── Tool iteration loop ───
        if available_tools:
            for iteration in range(max_iterations):
                try:
                    # Call provider-neutral tool turn
                    turn_result = await provider.tool_turn(
                        messages=messages,
                        tools=available_tools,
                        temperature=temperature,
                        max_tokens=600,
                    )

                    tool_calls = turn_result.get("tool_calls", [])
                    content = turn_result.get("content")

                    # If the model wants to call a tool
                    if tool_calls:
                        canonical_tool_calls = []
                        for tc in tool_calls:
                            tc_id = tc.get("id") or f"call_{uuid.uuid4().hex[:8]}"
                            fn_name = tc.get("name", "")
                            fn_args = tc.get("arguments", {})
                            if isinstance(fn_args, str):
                                try:
                                    fn_args = json.loads(fn_args)
                                except Exception:
                                    fn_args = {}
                            canonical_tool_calls.append({
                                "id": tc_id,
                                "name": fn_name,
                                "arguments": fn_args
                            })

                        messages.append({
                            "role": "assistant",
                            "content": content or "",
                            "tool_calls": canonical_tool_calls
                        })

                        # Execute each tool call
                        for idx, tool_call in enumerate(canonical_tool_calls):
                            fn_name = tool_call.get("name")
                            fn_args = tool_call.get("arguments", {})

                            # Yield status update
                            yield {"token": "", "provider": provider_name, "tool_call": fn_name, "status": "executing"}

                            result = await self._execute_tool(fn_name, fn_args)
                            self.tool_results.append({
                                "tool": fn_name,
                                "args": fn_args,
                                "result": result
                            })

                            # Add tool result in canonical format
                            tc_id = tool_call["id"]
                            messages.append({
                                "role": "tool",
                                "tool_call_id": tc_id,
                                "content": str(result)
                            })

                        # Continue loop — LLM will process tool results
                        continue

                    # No tool calls — model wants to give a final response
                    break

                except Exception as e:
                    err_str = str(e)
                    print(f"Agent tool loop error (iteration {iteration}): {err_str}")
                    # If 413 occurs during tool loop, prune messages and break to direct stream
                    if "413" in err_str or "rate_limit_exceeded" in err_str or "Request too large" in err_str:
                        if len(messages) > 2:
                            messages = [messages[0], messages[-1]]
                    break

        # ─── Final streaming response ───
        accumulated_response = ""
        try:
            async for content in provider.stream_messages(
                messages=messages,
                temperature=temperature,
                max_tokens=max_final_tokens,
            ):
                if content:
                    accumulated_response += content
                    yield {"token": content, "provider": provider_name}

            # If any image tool was executed, ensure the image markdown is guaranteed in the output
            for img_md in self.pending_image_markdowns:
                url_match = re.search(r"\((/api/v1/library/files/[^)]+)\)", img_md)
                if not url_match or url_match.group(1) not in accumulated_response:
                    append_chunk = f"\n\n{img_md}\n\n"
                    accumulated_response += append_chunk
                    yield {"token": append_chunk, "provider": provider_name}

        except Exception as e:
            err_str = str(e)
            print(f"Agent streaming error: {err_str}")
            # Automatic self-healing for 413 token quota overflow:
            # Aggressively prune messages to system prompt + user question and retry with minimal max_tokens
            if "413" in err_str or "rate_limit_exceeded" in err_str or "Request too large" in err_str:
                try:
                    print("Agent: 413 rate limit encountered. Auto-pruning context and retrying...")
                    pruned_messages = [messages[0]]
                    if len(messages) > 1:
                        pruned_messages.append(messages[-1])
                    
                    async for content in provider.stream_messages(
                        messages=pruned_messages,
                        temperature=temperature,
                        max_tokens=1024,
                    ):
                        if content:
                            accumulated_response += content
                            yield {"token": content, "provider": provider_name}

                    for img_md in self.pending_image_markdowns:
                        url_match = re.search(r"\((/api/v1/library/files/[^)]+)\)", img_md)
                        if not url_match or url_match.group(1) not in accumulated_response:
                            append_chunk = f"\n\n{img_md}\n\n"
                            yield {"token": append_chunk, "provider": provider_name}
                    return
                except Exception as retry_err:
                    print(f"Agent retry after 413 failed: {retry_err}")

            error_msg = f"I apologize, but I encountered an error generating a response: {str(e)}"
            for word in error_msg.split(" "):
                yield {"token": word + " ", "provider": "error"}
                await asyncio.sleep(0.02)

    def get_tool_results(self) -> List[Dict[str, Any]]:
        """Returns tool execution results for metadata storage."""
        return self.tool_results
