import React, { useRef, useEffect } from 'react';
import {
  Copy, Check, ThumbsUp, ThumbsDown, User,
  AlertCircle, X
} from 'lucide-react';
import { ChatMessage } from '../../hooks/useConversation';
import { CodingTaskState, mapCodingStatusToActivity } from '../../hooks/useCodingTaskStream';
import { ChatComposer, ChatSubmitPayload } from '../ChatComposer';
import { EmptyConversation } from './EmptyConversation';
import { CodingActivity } from '../coding/CodingActivity';
import { SakuraLogo } from '../SakuraLogo';

export interface ConversationViewProps {
  messages: ChatMessage[];
  streamingResponse: string;
  streamingProvider: string;
  loadingResponse: boolean;
  streamError?: string | null;
  onDismissStreamError?: () => void;
  codingTasks?: Record<string, CodingTaskState>;
  activeCodingTask?: CodingTaskState | null;
  onCancelCodingTask?: (taskId: string) => void;
  onSendMessage: (payload: ChatSubmitPayload) => void;
  onStopGeneration: () => void;
  onCopyMessage: (content: string, idx: number) => void;
  copiedIdx: number | null;
  onFeedback: (msg: ChatMessage, idx: number, rating: 'positive' | 'negative') => void;
  feedbackState: Record<string, 'positive' | 'negative'>;
  onSelectPrompt: (prompt: string) => void;
  onImageLightbox?: (src: string, alt: string, meta?: any) => void;
  externalAttachment?: any;
  onClearExternalAttachment?: () => void;
}

export const ConversationView: React.FC<ConversationViewProps> = ({
  messages,
  streamingResponse,
  streamingProvider,
  loadingResponse,
  streamError,
  onDismissStreamError,
  codingTasks = {},
  activeCodingTask = null,
  onCancelCodingTask,
  onSendMessage,
  onStopGeneration,
  onCopyMessage,
  copiedIdx,
  onFeedback,
  feedbackState,
  onSelectPrompt,
  onImageLightbox,
  externalAttachment,
  onClearExternalAttachment
}) => {
  const chatEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, streamingResponse]);

  const isEmpty = messages.length === 0 && !streamingResponse && !loadingResponse;

  return (
    <div className="flex-1 flex flex-col h-full bg-[#000000] relative overflow-hidden">
      {/* Scrollable Message Area */}
      <div className="flex-1 overflow-y-auto sidebar-scroll px-4 md:px-8 py-6 space-y-6">
        {isEmpty ? (
          <EmptyConversation onSelectPrompt={onSelectPrompt} />
        ) : (
          <div className="max-w-3xl mx-auto space-y-6">
            {messages.map((msg, idx) => {
              const isUser = msg.role === 'user';
              const feedbackKey = msg.id || String(idx);
              const currentRating = feedbackState[feedbackKey];

              return (
                <div
                  key={idx}
                  className={`flex flex-col ${isUser ? 'items-end' : 'items-start'} space-y-2`}
                >
                  {/* Avatar & Sender Label */}
                  <div className={`flex items-center gap-2 text-xs text-neutral-400 ${isUser ? 'flex-row-reverse' : 'flex-row'}`}>
                    {isUser ? (
                      <div className="w-5 h-5 rounded-full bg-neutral-700 flex items-center justify-center text-white text-[10px]">
                        <User className="w-3 h-3" />
                      </div>
                    ) : (
                      <div className="w-5 h-5 rounded-full bg-[#ff7597]/20 flex items-center justify-center text-[#ff7597]">
                        <SakuraLogo size={14} />
                      </div>
                    )}
                    <span className="font-semibold text-neutral-300">
                      {isUser ? 'You' : 'Sakura'}
                    </span>
                    {msg.metadata?.model && (
                      <span className="text-[10px] text-neutral-500 font-mono">
                        {msg.metadata.model}
                      </span>
                    )}
                  </div>

                  {/* Message Bubble */}
                  <div
                    className={`rounded-2xl px-4 py-3 text-sm leading-relaxed max-w-2xl ${
                      isUser
                        ? 'bg-[#181818] text-white border border-white/10 rounded-tr-sm'
                        : 'bg-transparent text-neutral-100 rounded-tl-sm w-full'
                    }`}
                  >
                    <div className="whitespace-pre-wrap break-words">{msg.content}</div>

                    {/* Integrated Durable Coding Task Activity (live SSE + reconnect + history recovery) */}
                    {msg.metadata?.coding_task_id && codingTasks[msg.metadata.coding_task_id] ? (
                      (() => {
                        const ct = codingTasks[msg.metadata!.coding_task_id!];
                        return (
                          <CodingActivity
                            taskId={ct.taskId}
                            status={mapCodingStatusToActivity(ct.status)}
                            title={ct.title || 'Sakura Code Task'}
                            step={ct.phase}
                            workspaceName={ct.workspaceName || msg.metadata?.workspace_name}
                            tools={ct.tools}
                            diffText={ct.diffText}
                            verification={ct.verification}
                            reconnecting={ct.reconnecting}
                            error={ct.error}
                            onCancel={onCancelCodingTask ? () => onCancelCodingTask(ct.taskId) : undefined}
                          />
                        );
                      })()
                    ) : (
                      msg.metadata?.tool_calls && msg.metadata.tool_calls.length > 0 && (
                        <CodingActivity
                          status="completed"
                          tools={msg.metadata.tool_calls}
                          diffText={msg.metadata.diff}
                          verification={msg.metadata.verification}
                        />
                      )
                    )}
                  </div>

                  {/* Assistant Actions Bar */}
                  {!isUser && (
                    <div className="flex items-center gap-2 text-neutral-500 text-xs pl-1">
                      <button
                        onClick={() => onCopyMessage(msg.content, idx)}
                        className="flex items-center gap-1 p-1 hover:text-neutral-200 transition-colors"
                        title="Copy message"
                      >
                        {copiedIdx === idx ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                      </button>

                      <button
                        onClick={() => onFeedback(msg, idx, 'positive')}
                        className={`p-1 transition-colors ${currentRating === 'positive' ? 'text-emerald-400' : 'hover:text-neutral-200'}`}
                        title="Helpful"
                      >
                        <ThumbsUp className="w-3.5 h-3.5" />
                      </button>

                      <button
                        onClick={() => onFeedback(msg, idx, 'negative')}
                        className={`p-1 transition-colors ${currentRating === 'negative' ? 'text-rose-400' : 'hover:text-neutral-200'}`}
                        title="Not helpful"
                      >
                        <ThumbsDown className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  )}
                </div>
              );
            })}

            {/* Live Streaming Response */}
            {(streamingResponse || loadingResponse) && (
              <div className="flex flex-col items-start space-y-2">
                <div className="flex items-center gap-2 text-xs text-neutral-400">
                  <div className="w-5 h-5 rounded-full bg-[#ff7597]/20 flex items-center justify-center text-[#ff7597]">
                    <SakuraLogo size={14} />
                  </div>
                  <span className="font-semibold text-neutral-300">Sakura</span>
                  {streamingProvider && (
                    <span className="text-[10px] text-neutral-500 font-mono">
                      via {streamingProvider}
                    </span>
                  )}
                </div>

                <div className="text-sm leading-relaxed text-neutral-100 w-full pl-7">
                  {streamingResponse ? (
                    <div className="whitespace-pre-wrap break-words">{streamingResponse}</div>
                  ) : (
                    <div className="flex items-center gap-2 text-neutral-500 text-xs py-2">
                      <span className="w-2 h-2 rounded-full bg-[#ff7597] animate-pulse" />
                      <span>Thinking...</span>
                    </div>
                  )}

                  {activeCodingTask && !messages.some((m) => m.metadata?.coding_task_id === activeCodingTask.taskId) && (
                    <CodingActivity
                      taskId={activeCodingTask.taskId}
                      status={mapCodingStatusToActivity(activeCodingTask.status)}
                      title={activeCodingTask.title || 'Sakura Code Task'}
                      step={activeCodingTask.phase}
                      workspaceName={activeCodingTask.workspaceName || undefined}
                      tools={activeCodingTask.tools}
                      diffText={activeCodingTask.diffText}
                      verification={activeCodingTask.verification}
                      reconnecting={activeCodingTask.reconnecting}
                      error={activeCodingTask.error}
                      onCancel={onCancelCodingTask ? () => onCancelCodingTask(activeCodingTask.taskId) : undefined}
                    />
                  )}
                </div>
              </div>
            )}

            <div ref={chatEndRef} />
          </div>
        )}
      </div>

      {/* Bottom Composer Container */}
      <div className="shrink-0 p-4 border-t border-white/5 bg-[#000000]">
        <div className="max-w-3xl mx-auto space-y-2.5">
          {streamError && (
            <div
              role="alert"
              className="flex items-start justify-between gap-3 px-3.5 py-2.5 rounded-xl bg-rose-500/10 border border-rose-500/25 text-rose-300 text-xs"
            >
              <div className="flex items-start gap-2 min-w-0">
                <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-rose-400" />
                <span className="leading-relaxed break-words">{streamError}</span>
              </div>
              {onDismissStreamError && (
                <button
                  type="button"
                  onClick={onDismissStreamError}
                  className="p-0.5 rounded text-rose-300/70 hover:text-white shrink-0"
                  aria-label="Dismiss error"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
          )}

          <ChatComposer
            onSendMessage={onSendMessage}
            isGenerating={loadingResponse}
            onStopGeneration={onStopGeneration}
            externalAttachment={externalAttachment}
            onClearExternalAttachment={onClearExternalAttachment}
          />
        </div>
      </div>
    </div>
  );
};
