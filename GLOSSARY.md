# Source-grounded research assistant

It answers questions from an authorised collection of scholarly documents, and refuses when that
collection lacks the evidence.

## Language

**Run record**:
What is kept of one question asked from a **shell**: the question, the passages found, the answer,
refusal or error, and the model and prompt that produced it.
_Avoid_: log entry, history item

**Shell**:
A place a researcher asks a question from: the web UI, the single-question command or the
interactive loop. The evaluation and the article writer are not shells.
_Avoid_: client, frontend

**Conversation**:
The **run records** shown together: all those of one document, or all those asked of several sources.
_Avoid_: session, chat history
