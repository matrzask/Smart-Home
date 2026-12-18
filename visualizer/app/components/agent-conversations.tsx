"use client";

import { useState } from "react";
import {
  agentName,
  concernsRoom,
  conflictLines,
  contentLines,
  conversationFlow,
  performativeName,
  reasonText,
  summarize,
  type AgentMessage,
  type Conversation,
} from "@/lib/agent-messages";
import { Icon } from "./ui-icon";

function MessageLine({ message }: { message: AgentMessage }) {
  const reject = message.performative === "reject";
  return (
    <li className={reject ? "is-reject" : undefined}>
      <div className="message-head">
        <span className="performative">
          {performativeName(message.performative)} <small>{message.performative || "?"}</small>
        </span>
        <span>{agentName(message.sender)} → {agentName(message.receiver)}</span>
        {message.tick !== null && <time>krok {message.tick}</time>}
      </div>
      {contentLines(message.content).map((line, index) => <p key={index}>{line}</p>)}
      {conflictLines(message).map((line, index) => <p key={`c${index}`} className="message-conflict">{line}</p>)}
      {message.reason && <p className="message-reason">Uzasadnienie: {reasonText(message.reason)}</p>}
    </li>
  );
}

function ConversationRow({ entry }: { entry: Conversation }) {
  const [open, setOpen] = useState(false);
  const { title, who, reason, details, badge } = summarize(entry);
  const tone = badge?.tone ?? "info";
  return (
    <article className={`event-row conversation-row tone-${tone}`}>
      <span className={`event-icon ${tone === "bad" ? "fault" : tone === "ok" ? "presence" : "device"}`}>
        <Icon name={tone === "bad" ? "alert" : tone === "ok" ? "check" : "people"} size={16} />
      </span>
      <div className="event-copy">
        <div className="event-meta">
          <span>{who}</span>
          {entry.tick !== null && <time>krok {entry.tick}</time>}
        </div>
        <div className="conversation-title">
          <h3>{title}</h3>
          {badge && <span className={`outcome ${badge.tone}`}>{badge.label}</span>}
        </div>
        {reason && <p>Uzasadnienie: {reasonText(reason)}</p>}
        {details.map((line, index) => <p key={index} className="conversation-detail">{line}</p>)}
        <button type="button" className="conversation-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
          <Icon name="chevron" size={13} />
          {open ? "Zwiń" : "Pokaż"} ({entry.messages.length}): {conversationFlow(entry.messages)}
        </button>
        {open && (
          <ol className="conversation">
            {entry.messages.map((message, index) => <MessageLine key={index} message={message} />)}
          </ol>
        )}
      </div>
    </article>
  );
}

export function AgentConversations({ conversations, room }: { conversations: Conversation[]; room: string }) {
  const [showRoomStates, setShowRoomStates] = useState(false);
  const visible = conversations.filter((entry) =>
    (showRoomStates || !entry.roomState) && (room === "all" || concernsRoom(entry, room)));
  return (
    <>
      <label className="conversation-filter">
        <input type="checkbox" checked={showRoomStates} onChange={(event) => setShowRoomStates(event.target.checked)} />
        Pokaż stany pokoi (room_state)
      </label>
      <div className="event-list" aria-label="Ostatnie rozmowy agentów">
        {visible.length ? visible.map((entry) => <ConversationRow key={entry.key} entry={entry} />) : (
          <div className="empty-journal">
            <h3>{conversations.length ? "Nic nie pasuje do filtrów" : "Brak rozmów agentów"}</h3>
            <p>Wiadomości między agentami pojawią się tutaj, zgrupowane po rozmowie.</p>
          </div>
        )}
      </div>
      <div className="journal-footer">
        <span>{visible.length} rozmów · maks. 60</span>
        <span>Najnowsze na górze</span>
      </div>
    </>
  );
}
