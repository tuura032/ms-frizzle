(function () {
  "use strict";

  var GENERIC_BAD = "Something went wrong. Try again!";
  var NETWORK_MSG = "The Magic School Bus is in the shop for a tune-up. Try again in a minute!";
  var AUTOREAD_KEY = "frizzle.autoread";
  var HOW_QUESTION = "How do we know?";

  var chat = document.getElementById("chat");
  var startersEl = document.getElementById("starters");
  var heroEl = document.getElementById("hero");
  var askForm = document.getElementById("ask-form");
  var questionEl = document.getElementById("question");
  var askBtn = document.getElementById("ask-btn");
  var thinking = document.getElementById("thinking");
  var newBtn = document.getElementById("new-btn");
  var autoread = document.getElementById("autoread");

  var hasSpeech = typeof window !== "undefined" && "speechSynthesis" in window;

  var conversationId = newConversationId();
  var inFlight = false;

  // D14: 32 lowercase hex chars from crypto.getRandomValues (16 bytes).
  function newConversationId() {
    var bytes = new Uint8Array(16);
    crypto.getRandomValues(bytes);
    var hex = "";
    for (var i = 0; i < bytes.length; i++) {
      hex += bytes[i].toString(16).padStart(2, "0");
    }
    return hex;
  }

  // All text is set with textContent, never innerHTML.
  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) {
      node.className = className;
    }
    if (text !== undefined) {
      node.textContent = text;
    }
    return node;
  }

  // ---- Speech (R26) ----
  function pickVoice() {
    var voices = window.speechSynthesis.getVoices();
    var preferred = /female|samantha|zira|jenny|aria|karen/i;
    var en = voices.filter(function (v) {
      return v.lang && v.lang.toLowerCase().indexOf("en") === 0;
    });
    for (var i = 0; i < en.length; i++) {
      if (preferred.test(en[i].name)) {
        return en[i];
      }
    }
    if (en.length) {
      return en[0];
    }
    return null;
  }

  function speak(text) {
    if (!hasSpeech) {
      return;
    }
    var synth = window.speechSynthesis;
    if (synth.speaking) {
      synth.cancel();
      return;
    }
    var utterance = new SpeechSynthesisUtterance(text);
    var voice = pickVoice();
    if (voice) {
      utterance.voice = voice;
    }
    utterance.rate = 0.95;
    utterance.pitch = 1.1;
    synth.speak(utterance);
  }

  function stopSpeaking() {
    if (hasSpeech && window.speechSynthesis.speaking) {
      window.speechSynthesis.cancel();
    }
  }

  // ---- Starters (R22) ----
  function loadStarters() {
    return fetch("/api/starters?n=6")
      .then(function (r) {
        return r.json();
      })
      .then(function (data) {
        var list = data.starters || [];
        startersEl.textContent = "";
        list.forEach(function (q) {
          var btn = el("button", "starter", q);
          btn.type = "button";
          btn.addEventListener("click", function () {
            askQuestion(q, true);
          });
          startersEl.appendChild(btn);
        });
        startersEl.hidden = list.length === 0;
      })
      .catch(function () {
        startersEl.hidden = true;
      });
  }

  function hideStarters() {
    startersEl.hidden = true;
    heroEl.hidden = true;
    startersEl.textContent = "";
  }

  // ---- Layout helpers ----
  function markHasTurn() {
    newBtn.hidden = false;
  }

  // R32: only the newest answer may keep a "How do we know?" button.
  function removeHowBtns() {
    var btns = chat.querySelectorAll(".how-btn");
    for (var i = 0; i < btns.length; i++) {
      btns[i].parentNode.removeChild(btns[i]);
    }
  }

  function scrollBottom() {
    var last = chat.lastElementChild;
    if (last && last.scrollIntoView) {
      last.scrollIntoView({ block: "end", behavior: "smooth" });
    }
  }

  // ---- Asking (R23) ----
  function askQuestion(rawQuestion, addKidBubble) {
    var question = (rawQuestion || "").trim();
    if (!question || inFlight) {
      return;
    }
    inFlight = true;

    if (addKidBubble) {
      chat.appendChild(el("div", "msg kid", question));
    }
    hideStarters();
    questionEl.value = "";
    questionEl.disabled = true;
    askBtn.disabled = true;
    thinking.hidden = false;

    var payload = { conversation_id: conversationId, question: question };

    fetch("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    })
      .then(function (resp) {
        return resp
          .json()
          .then(function (data) {
            return { ok: resp.ok, status: resp.status, data: data };
          })
          .catch(function () {
            return { ok: resp.ok, status: resp.status, data: {} };
          });
      })
      .then(function (result) {
        thinking.hidden = true;
        if (result.ok) {
          onAnswer(result.data, question);
        } else if (result.status === 400) {
          showError(result.data.message || GENERIC_BAD, false, null);
        } else {
          markHasTurn();
          showError(result.data.message || NETWORK_MSG, true, question);
        }
      })
      .catch(function () {
        thinking.hidden = true;
        showError(NETWORK_MSG, true, question);
      })
      .then(function () {
        inFlight = false;
        questionEl.disabled = false;
        askBtn.disabled = false;
        questionEl.focus();
      });
  }

  function onAnswer(data, question) {
    removeHowBtns();
    var msg = el("div", "msg frizzle");
    var face = el("img", "bubble-avatar");
    face.src = "/art/avatar";
    face.alt = "";
    msg.appendChild(face);
    var paragraphs = String(data.answer || "").split("\n\n");
    paragraphs.forEach(function (p) {
      if (p !== "") {
        msg.appendChild(el("p", null, p));
      }
    });

    if (hasSpeech) {
      var speakBtn = el("button", "speak-btn", "🔊");
      speakBtn.type = "button";
      speakBtn.setAttribute("aria-label", "Read aloud");
      speakBtn.addEventListener("click", function () {
        speak(data.answer);
      });
      msg.appendChild(speakBtn);
    }

    if (data.episode) {
      msg.appendChild(el("div", "episode-card", "📺 Watch next: " + data.episode.display));
    }

    if (data.suggestion) {
      var sug = el("button", "suggestion", data.suggestion);
      sug.type = "button";
      sug.addEventListener("click", function () {
        askQuestion(data.suggestion, true);
      });
      msg.appendChild(sug);
    }

    // R32: only on a model answer to a learning question, and not right after
    // asking "How do we know?" itself.
    if (
      data.kind === "learning" &&
      data.source === "model" &&
      question !== HOW_QUESTION
    ) {
      var howBtn = el("button", "how-btn", "🔍 How do we know?");
      howBtn.type = "button";
      howBtn.addEventListener("click", function () {
        askQuestion(HOW_QUESTION, true);
      });
      msg.appendChild(howBtn);
    }

    chat.appendChild(msg);
    if (hasSpeech && autoread.checked) {
      speak(data.answer);
    }
    markHasTurn();
    scrollBottom();
  }

  // ---- Errors (R24) ----
  function showError(message, retry, question) {
    var msg = el("div", "msg error", message);
    if (retry && question) {
      var btn = el("button", "retry-btn", "Try again");
      btn.type = "button";
      btn.addEventListener("click", function () {
        askQuestion(question, false);
      });
      msg.appendChild(btn);
    }
    chat.appendChild(msg);
    scrollBottom();
  }

  // ---- New adventure (R25) ----
  function newAdventure() {
    stopSpeaking();
    removeHowBtns();
    chat.textContent = "";
    conversationId = newConversationId();
    inFlight = false;
    thinking.hidden = true;
    questionEl.disabled = false;
    askBtn.disabled = false;
    newBtn.hidden = true;
    heroEl.hidden = false;
    questionEl.focus();
    loadStarters();
  }

  // ---- Autoplay preference (R26) ----
  function loadAutoread() {
    var on = false;
    try {
      on = localStorage.getItem(AUTOREAD_KEY) === "true";
    } catch (e) {
      on = false;
    }
    autoread.checked = on;
  }

  function saveAutoread() {
    try {
      localStorage.setItem(AUTOREAD_KEY, autoread.checked ? "true" : "false");
    } catch (e) {
      // ignore
    }
  }

  // ---- Wiring ----
  askForm.addEventListener("submit", function (e) {
    e.preventDefault();
    askQuestion(questionEl.value, true);
  });

  newBtn.addEventListener("click", newAdventure);
  autoread.addEventListener("change", saveAutoread);

  if (!hasSpeech) {
    var label = autoread.closest(".autoread");
    if (label) {
      label.hidden = true;
    }
  }

  loadAutoread();
  loadStarters();
  questionEl.focus();
})();
