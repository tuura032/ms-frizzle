(function () {
  "use strict";

  var PIN_KEY = "frizzle.parentPin";

  var pinForm = document.getElementById("pin-form");
  var pinInput = document.getElementById("pin-input");
  var pinError = document.getElementById("pin-error");
  var parentMain = document.getElementById("parent-main");
  var statusEl = document.getElementById("status");
  var providerSelect = document.getElementById("provider-select");
  var providerSave = document.getElementById("provider-save");
  var voiceStatus = document.getElementById("voice-status");
  var voiceSelect = document.getElementById("voice-select");
  var voiceSave = document.getElementById("voice-save");
  var speakerStatus = document.getElementById("speaker-status");
  var speakerSelect = document.getElementById("speaker-select");
  var speakerSave = document.getElementById("speaker-save");
  var flaggedOnly = document.getElementById("flagged-only");
  var conversationsEl = document.getElementById("conversations");
  var deleteAllBtn = document.getElementById("delete-all-btn");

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

  // ---- Pin (R28) ----
  function getPin() {
    try {
      return sessionStorage.getItem(PIN_KEY) || "";
    } catch (e) {
      return "";
    }
  }

  function setPin(pin) {
    try {
      sessionStorage.setItem(PIN_KEY, pin);
    } catch (e) {
      // ignore
    }
  }

  function clearPin() {
    try {
      sessionStorage.removeItem(PIN_KEY);
    } catch (e) {
      // ignore
    }
  }

  function showLocked() {
    parentMain.hidden = true;
    pinForm.hidden = false;
    pinInput.focus();
  }

  function showMain() {
    pinForm.hidden = true;
    pinError.hidden = true;
    parentMain.hidden = false;
    loadStatus();
    loadProviders();
    loadVoice();
    loadSpeaker();
    loadConversations();
  }

  // Every /api/parent/* call carries the pin; a 401 drops back to the pin form.
  function parentFetch(url, options) {
    options = options || {};
    var headers = { "X-Parent-Pin": getPin() };
    if (options.headers) {
      for (var key in options.headers) {
        headers[key] = options.headers[key];
      }
    }
    options.headers = headers;
    return fetch(url, options).then(function (resp) {
      if (resp.status === 401) {
        clearPin();
        showLocked();
      }
      return resp;
    });
  }

  function tryUnlock(pin) {
    pinError.hidden = true;
    return fetch("/api/parent/status", { headers: { "X-Parent-Pin": pin } })
      .then(function (resp) {
        if (resp.status === 401) {
          pinError.hidden = false;
          pinError.textContent = "Wrong PIN";
          pinInput.focus();
          return;
        }
        if (resp.ok) {
          setPin(pin);
          showMain();
        }
      })
      .catch(function () {
        pinError.hidden = false;
        pinError.textContent = "Could not reach the bus. Try again.";
      });
  }

  // ---- Status and provider (R29) ----
  function loadStatus() {
    statusEl.textContent = "Loading…";
    parentFetch("/api/parent/status")
      .then(function (resp) {
        return resp.json().catch(function () {
          return {};
        });
      })
      .then(function (data) {
        var label = data.provider && data.provider.label ? data.provider.label : "unknown";
        var model = data.model || "unknown";
        var reach = data.reachable ? "reachable" : "not reachable";
        statusEl.textContent = label + " — " + model + " — " + reach;
      })
      .catch(function () {
        statusEl.textContent = "unknown — unknown — not reachable";
      });
  }

  function loadProviders() {
    parentFetch("/api/parent/providers")
      .then(function (resp) {
        return resp.json().catch(function () {
          return {};
        });
      })
      .then(function (data) {
        providerSelect.textContent = "";
        (data.providers || []).forEach(function (p) {
          var opt = el("option", null, p.label);
          opt.value = p.id;
          providerSelect.appendChild(opt);
        });
        if (data.active) {
          providerSelect.value = data.active;
        }
      })
      .catch(function () {
        providerSelect.textContent = "";
      });
  }

  function saveProvider() {
    parentFetch("/api/parent/providers", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ active: providerSelect.value }),
    })
      .then(function (resp) {
        return resp
          .json()
          .catch(function () {
            return {};
          })
          .then(function (data) {
            return { ok: resp.ok, data: data };
          });
      })
      .then(function (result) {
        if (result.ok && result.data.active) {
          providerSelect.value = result.data.active;
        } else if (!result.ok) {
          statusEl.textContent = result.data.message || "Could not save the provider.";
        }
        loadStatus();
      })
      .catch(function () {
        loadStatus();
      });
  }

  // ---- Read-aloud voice (R35) ----
  function voiceOptions(current) {
    var seen = {};
    var voices = [];
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      voices = window.speechSynthesis.getVoices().filter(function (v) {
        return v.lang && v.lang.toLowerCase().indexOf("en") === 0;
      });
    }
    voices.forEach(function (v) {
      if (seen[v.name]) {
        return;
      }
      seen[v.name] = true;
      var opt = el("option", null, v.lang ? v.name + " (" + v.lang + ")" : v.name);
      opt.value = v.name;
      voiceSelect.appendChild(opt);
    });
    if (current !== "auto" && !seen[current]) {
      var saved = el("option", null, current);
      saved.value = current;
      voiceSelect.appendChild(saved);
    }
  }

  function renderVoiceSelect(current) {
    voiceSelect.textContent = "";
    var auto = el("option", null, "Auto — best available voice");
    auto.value = "auto";
    voiceSelect.appendChild(auto);
    voiceOptions(current);
    voiceSelect.value = current;
  }

  function loadVoice() {
    parentFetch("/api/parent/voice")
      .then(function (resp) {
        return resp.json().catch(function () {
          return {};
        });
      })
      .then(function (data) {
        var current = data.voice && typeof data.voice === "string" ? data.voice : "auto";
        renderVoiceSelect(current);
      })
      .catch(function () {
        renderVoiceSelect("auto");
      });
  }

  function saveVoice() {
    parentFetch("/api/parent/voice", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ voice: voiceSelect.value }),
    })
      .then(function (resp) {
        return resp
          .json()
          .catch(function () {
            return {};
          })
          .then(function (data) {
            return { ok: resp.ok, data: data };
          });
      })
      .then(function (result) {
        if (result.ok && result.data.voice) {
          voiceSelect.value = result.data.voice;
          voiceStatus.hidden = true;
        } else if (!result.ok) {
          voiceStatus.textContent = result.data.message || "Could not save the voice.";
          voiceStatus.hidden = false;
        }
      })
      .catch(function () {
        voiceStatus.textContent = "Could not reach the bus. Try again.";
        voiceStatus.hidden = false;
      });
  }

  // ---- Spoken voice from the server (R38) ----
  function renderSpeakerSelect(current, list) {
    speakerSelect.textContent = "";
    if (!list || !list.length) {
      var off = el("option", null, "Not set up — using this device's voice");
      off.value = "";
      speakerSelect.appendChild(off);
      speakerSelect.disabled = true;
      speakerSave.disabled = true;
      return;
    }
    speakerSelect.disabled = false;
    speakerSave.disabled = false;
    list.forEach(function (v) {
      var opt = el("option", null, v.label + " (" + v.id + ")");
      opt.value = v.id;
      speakerSelect.appendChild(opt);
    });
    if (current && !list.some(function (v) { return v.id === current; })) {
      var extra = el("option", null, current);
      extra.value = current;
      speakerSelect.appendChild(extra);
    }
    if (current) {
      speakerSelect.value = current;
    }
  }

  function loadSpeaker() {
    parentFetch("/api/parent/speaker")
      .then(function (resp) {
        return resp.json().catch(function () { return {}; });
      })
      .then(function (data) {
        renderSpeakerSelect(data.voice || "", data.voices);
      })
      .catch(function () {
        renderSpeakerSelect("", []);
      });
  }

  function saveSpeaker() {
    var chosen = speakerSelect.value;
    if (!chosen) {
      return;
    }
    parentFetch("/api/parent/speaker", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ voice: chosen }),
    })
      .then(function (resp) {
        return resp
          .json()
          .catch(function () { return {}; })
          .then(function (data) { return { ok: resp.ok, data: data }; });
      })
      .then(function (result) {
        if (result.ok && result.data.voice) {
          speakerSelect.value = result.data.voice;
          speakerStatus.hidden = true;
        } else {
          speakerStatus.textContent = result.data.message || "Could not save that voice.";
          speakerStatus.hidden = false;
        }
      })
      .catch(function () {
        speakerStatus.textContent = "Could not reach the bus. Try again.";
        speakerStatus.hidden = false;
      });
  }

  // ---- Transcript (R30) ----
  function formatLocalTime(iso) {
    var d = new Date(iso);
    if (isNaN(d.getTime())) {
      return String(iso);
    }
    return d.toLocaleString();
  }

  function renderTurn(t) {
    var turn = el("div", "turn");
    if (t.flagged) {
      turn.classList.add("flagged");
    }
    turn.appendChild(el("div", "turn-q", t.question));
    var meta = el("div", "turn-meta");
    meta.appendChild(el("span", "kind-badge", t.kind || "error"));
    var detail = t.model + " · " + (t.ms_classify + t.ms_answer) + " ms";
    if (t.episode_id) {
      detail += " · " + t.episode_id;
    }
    meta.appendChild(el("span", "turn-detail", detail));
    turn.appendChild(meta);
    turn.appendChild(el("div", "turn-a", t.answer));
    return turn;
  }

  function renderConversations(list) {
    conversationsEl.textContent = "";
    if (list.length === 0) {
      conversationsEl.appendChild(el("div", "empty", "No conversations yet."));
      return;
    }
    list.forEach(function (conv) {
      var card = el("div", "conv");
      if (conv.flagged) {
        card.classList.add("flagged");
      }
      card.appendChild(el("div", "conv-head", formatLocalTime(conv.started_at)));
      (conv.turns || []).forEach(function (t) {
        card.appendChild(renderTurn(t));
      });
      conversationsEl.appendChild(card);
    });
  }

  function loadConversations() {
    var url = flaggedOnly.checked
      ? "/api/parent/conversations?flagged=1&limit=50"
      : "/api/parent/conversations?limit=50";
    parentFetch(url)
      .then(function (resp) {
        return resp.json().catch(function () {
          return {};
        });
      })
      .then(function (data) {
        renderConversations(data.conversations || []);
      })
      .catch(function () {
        renderConversations([]);
      });
  }

  // ---- Delete (R31) ----
  function deleteAll() {
    if (!window.confirm("Delete all transcripts?")) {
      return;
    }
    parentFetch("/api/parent/conversations", { method: "DELETE" })
      .then(function () {
        loadConversations();
      })
      .catch(function () {
        loadConversations();
      });
  }

  // ---- Wiring ----
  pinForm.addEventListener("submit", function (e) {
    e.preventDefault();
    var pin = pinInput.value;
    if (pin === "") {
      pinInput.focus();
      return;
    }
    tryUnlock(pin);
  });

  providerSave.addEventListener("click", saveProvider);
  voiceSave.addEventListener("click", saveVoice);
  speakerSave.addEventListener("click", saveSpeaker);
  flaggedOnly.addEventListener("change", loadConversations);
  deleteAllBtn.addEventListener("click", deleteAll);

  var storedPin = getPin();
  if (storedPin) {
    fetch("/api/parent/status", { headers: { "X-Parent-Pin": storedPin } }).then(function (resp) {
      if (resp.ok) {
        showMain();
      } else {
        clearPin();
        showLocked();
      }
    });
  } else {
    showLocked();
  }
})();
