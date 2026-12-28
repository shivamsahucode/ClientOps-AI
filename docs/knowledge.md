# Phase 20 · Workspace knowledge and local RAG

Run `.\clientops.cmd` to apply migration 013 and start ClientOps. Open **Knowledge base**. An admin can add or edit a runbook, FAQ, or reviewed incident resolution. Paste plain text or Markdown up to 40,000 characters. All workspace readers can see the full document. Remove credentials, personal data and confidential customer details first.

## Try it

1. Add a document titled **Billing timeouts** containing “For a billing timeout, check the Redis queue depth first.”
2. Search for **billing timeout**. Expand a numbered passage or open the full document.
3. Ask local AI “What should I check for billing timeout?” Compare the answer with its cited source. If no source matches, try a service name or an exact error code.
4. From **Alert inbox**, open an alert. Its service and title prefill the question. Review or edit it before submitting. Nothing is submitted automatically.

## How retrieval works

PostgreSQL indexes overlapping passages of up to 1,100 characters with 120 characters of overlap. Search uses English full-text ranking over title and content, with up to 40 distinct query terms and four results. This is lexical retrieval. Synonyms and questions in other languages may need more precise terms. Edits rebuild the index transactionally. Deletion removes the document and its passages. Database row policies and workspace filters scope both tables.

**Search documents** does not use a model. **Ask local AI** sends only the question and matching titles and passages to Ollama on 127.0.0.1:11434 using the installed llama3.2:latest model. No cloud fallback or automatic downloads. Start Ollama locally if needed. If the model is missing, busy, unavailable or cannot cite an answer, review the retrieved passages directly. ClientOps does not save a question history.

Citation numbers are checked against the retrieved passages. This cannot prove factual accuracy. Review evidence before acting. The model has no tools and cannot run commands, open pull requests or modify incidents.
