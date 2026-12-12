# Recorded MCP session (fictional demo site)

## 1. `initialize`

Request:
```json
{
 "jsonrpc": "2.0",
 "id": 1,
 "method": "initialize",
 "params": {
  "protocolVersion": "2025-06-18",
  "capabilities": {},
  "clientInfo": {
   "name": "demo",
   "version": "1"
  }
 }
}
```

Result:
```json
{
 "protocolVersion": "2025-06-18",
 "capabilities": {
  "tools": {
   "listChanged": false
  }
 },
 "serverInfo": {
  "name": "consentcrawl",
  "title": "ConsentCrawl",
  "version": "1.0.0"
 },
 "instructions": "Search documentation that was collected with consent checks for retrieval. Answer only from returned text and cite each fact with its cite_url. If nothing relevant comes back, say so."
}
```

## 2. `tools/call → search_docs`

Request:
```json
{
 "jsonrpc": "2.0",
 "id": 2,
 "method": "tools/call",
 "params": {
  "name": "search_docs",
  "arguments": {
   "query": "how do I update a note",
   "k": 2
  }
 }
}
```

Result:
```json
{
 "query": "how do I update a note",
 "results": [
  {
   "score": 4.727,
   "title": "Notes API",
   "section": "Notes API > Update a note",
   "text": "`PATCH /notes/{id}` changes the title, body or folder. Send only the fields you want to change.",
   "cite_url": "https://docs.orbitnotes.example/docs/api/notes/#update-note",
   "fetched_at": "2026-12-11T06:00:06Z",
   "consent": "allowed/explicit"
  },
  {
   "score": 0.48,
   "title": "Webhooks",
   "section": "Webhooks > Events",
   "text": "| Event | When |\n|---|---|\n| `note.created` | A note is created |\n| `note.updated` | A note is saved with changes |\n| `note.deleted` | A note is moved to trash |",
   "cite_url": "https://docs.orbitnotes.example/docs/api/webhooks/#events",
   "fetched_at": "2026-12-11T06:00:07Z",
   "consent": "allowed/explicit"
  }
 ]
}
```

## 3. `tools/call → consent_report`

Request:
```json
{
 "jsonrpc": "2.0",
 "id": 3,
 "method": "tools/call",
 "params": {
  "name": "consent_report",
  "arguments": {
   "url": "https://docs.orbitnotes.example/docs/beta/ai-summaries/"
  }
 }
}
```

Result:
```json
{
 "url": "https://docs.orbitnotes.example/docs/beta/ai-summaries/",
 "status": "skipped",
 "detail": "robots.txt Content-Usage ai-use=n",
 "consent": {
  "decision": "denied",
  "basis": "refused",
  "reasons": [
   "robots.txt Content-Usage ai-use=n"
  ],
  "signals": {
   "robots": "allow",
   "content-signal": "ai-input=yes",
   "content-usage": "robots.txt Content-Usage: ai-use=n"
  }
 }
}
```

## 4. `tools/call → recent_changes`

Request:
```json
{
 "jsonrpc": "2.0",
 "id": 4,
 "method": "tools/call",
 "params": {
  "name": "recent_changes",
  "arguments": {
   "limit": 4
  }
 }
}
```

Result:
```json
{
 "run_id": 2,
 "changes": [
  {
   "op": "upsert",
   "id": "2e51ab37b53103a3",
   "url": "https://docs.orbitnotes.example/docs/install/",
   "reason": "changed",
   "section": "Install Orbit Notes"
  },
  {
   "op": "upsert",
   "id": "59562b5849343af2",
   "url": "https://docs.orbitnotes.example/docs/install/",
   "reason": "changed",
   "section": "Install Orbit Notes > macOS"
  },
  {
   "op": "upsert",
   "id": "a8f67626359cb544",
   "url": "https://docs.orbitnotes.example/docs/api/notes/",
   "reason": "added",
   "section": "Notes API > Update a note"
  },
  {
   "op": "upsert",
   "id": "2d61666eeb63f23a",
   "url": "https://docs.orbitnotes.example/docs/api/webhooks/",
   "reason": "added",
   "section": "Webhooks"
  }
 ],
 "total": 10
}
```
