"use client";

import { ArrowLeft, Bot, Send } from "lucide-react";
import { useState } from "react";

const FAQS = [
  {
    question: "Como faço uma reserva?",
    keywords: ["reservo","reserva", "reservar", "agendar", "agendo"],
    answer: "Escolha o dia e os blocos de horário consecutivos, selecione o arquivo G-code já fatiado para esta máquina e confirme a reserva.",
  },
  {
    question: "Quanto custa e como pago?",
    keywords: ["preco","pago", "custo", "custa", "pagar", "pagamento", "credito", "creditos","valores", "valor"],
    answer: "O preço é exibido em créditos por hora. O total da reserva aparece antes de confirmar; os créditos ficam vinculados à reserva e o pagamento ao fornecedor depende de um recibo válido.",
  },
  {
    question: "Quais arquivos posso enviar?",
    keywords: ["arquivos", "arquivo", "g-code", "gcode", "formato", "formatos","extensao","extensões"],
    answer: "Envie um G-code já fatiado e preparado para a máquina. São aceitas extensões .gcode, .gco, .g, .nc, .ngc e .tap.",
  },
  {
    question: "Como vejo os horários disponíveis?",
    keywords: ["horario", "horarios", "disponibilidade", "disponivel", "livre", "agenda", "agendamento"],
    answer: "Os horários livres aparecem por dia em blocos de 30 minutos. Para reservar mais de um bloco, escolha horários consecutivos.",
  },
  {
    question: "Quais materiais e dimensões a máquina aceita?",
    keywords: ["material", "materiais", "dimensao", "dimensoes", "volume", "bico"],
    answer: "Os materiais, o volume útil e as demais especificações estão na ficha de cada máquina no marketplace.",
  },
];

type ChatMessage = { author: "user" | "bot"; text: string };

const WELCOME_MESSAGE: ChatMessage = {
  author: "bot",
  text: "Olá! Posso ajudar com dúvidas sobre reservas, pagamentos, arquivos e horários.",
};

function normalize(text: string) {
  return text.toLocaleLowerCase("pt-BR").normalize("NFD").replace(/[\u0300-\u036f]/g, "");
}

export function FaqChat() {
  const [messages, setMessages] = useState<ChatMessage[]>([WELCOME_MESSAGE]);
  const [question, setQuestion] = useState("");

  function backToOptions() {
    setMessages([WELCOME_MESSAGE]);
    setQuestion("");
  }

  function ask(text: string) {
    const trimmed = text.trim();
    if (!trimmed) return;
    const normalized = normalize(trimmed);
    const faq = FAQS.find(({ question: title, keywords }) =>
      [title, ...keywords].some((term) => normalized.includes(normalize(term))),
    );
    const answer = faq?.answer ?? "Ainda não encontrei uma resposta para essa dúvida. Posso ajudar com reservas, preços, arquivos aceitos, horários ou informações das máquinas.";
    setMessages((current) => [...current, { author: "user", text: trimmed }, { author: "bot", text: answer }]);
    setQuestion("");
  }

  return (
    <div className="flex h-[34rem] min-w-0 flex-col overflow-hidden rounded-xl border border-slate-800 bg-slate-900/60">
      <div className="flex items-center gap-2 border-b border-slate-800 px-5 py-3.5 text-sm font-semibold text-white">
        <Bot className="h-4 w-4 text-blue-400" /> Dúvidas frequentes
      </div>
      <div className="flex flex-1 flex-col gap-3 overflow-y-auto bg-slate-950/30 p-4" aria-live="polite">
        {messages.map((message, index) => (
          <div
            key={`${index}-${message.author}`}
            className={`max-w-[90%] rounded-xl px-3 py-2 text-sm leading-relaxed ${
              message.author === "user"
                ? "self-end bg-blue-700 text-white"
                : "self-start border border-slate-800 bg-slate-950/80 text-slate-200"
            }`}
          >
            {message.text}
          </div>
        ))}
        {messages.length > 1 && (
          <button
            type="button"
            onClick={backToOptions}
            className="inline-flex items-center gap-1.5 self-start rounded-lg border border-blue-700/60 px-3 py-1.5 text-xs font-medium text-blue-200 hover:border-blue-500 hover:bg-blue-950"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Voltar às opções
          </button>
        )}
        {messages.length === 1 && (
          <div className="mt-1 flex flex-col items-start gap-2">
            {FAQS.map(({ question: prompt }) => (
              <button
                key={prompt}
                type="button"
                onClick={() => ask(prompt)}
                className="rounded-full border border-blue-700/60 bg-slate-900 px-3 py-1.5 text-left text-xs text-blue-200 hover:border-blue-500 hover:bg-blue-950"
              >
                {prompt}
              </button>
            ))}
          </div>
        )}
      </div>
      <form
        className="flex gap-2 border-t border-slate-800 bg-slate-900/60 p-3"
        onSubmit={(event) => {
          event.preventDefault();
          ask(question);
        }}
      >
        <input
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          placeholder="Digite sua dúvida…"
          aria-label="Digite sua dúvida"
          className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder:text-slate-400 focus:border-blue-500 focus:outline-none"
        />
        <button
          type="submit"
          disabled={!question.trim()}
          aria-label="Enviar dúvida"
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-blue-600 text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-800 disabled:text-slate-500"
        >
          <Send className="h-4 w-4" />
        </button>
      </form>
    </div>
  );
}
