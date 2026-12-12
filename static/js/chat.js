(() => {
  const gettext = window.gettext || (message => message);
  const app = document.querySelector("[data-chat-app]");
  if (!app) return;

  const chatLog = document.getElementById("peertrain-chat-log");
  const chatForm = document.querySelector("[data-chat-form]");
  const composer = document.getElementById("id_content");
  const sendButton = document.querySelector("[data-chat-send]");
  const finishButton = document.querySelector("[data-chat-finish]");
  const finishLabel = document.querySelector("[data-chat-finish-label]");
  const actionButtons = document.querySelectorAll("[data-chat-action]");
  const testRepliesToggle = document.querySelector(".peertrain-test-replies-toggle");
  const pendingTemplate = document.querySelector("[data-ai-pending-template]");
  const jumpToLatestButton = document.querySelector("[data-jump-latest]");
  const errorBox = document.querySelector("[data-chat-error]");
  const errorText = document.querySelector("[data-chat-error-text]");
  const retryOpeningButton = document.querySelector("[data-retry-opening]");
  const reloadConversationLink = document.querySelector("[data-reload-conversation]");
  const noticeBox = document.querySelector("[data-chat-notice]");
  const guidanceSidebar = document.querySelector("[data-guidance-sidebar]");
  const guidanceToggles = document.querySelectorAll("[data-guidance-toggle]");
  const guidanceMobileToggle = document.querySelector("[data-guidance-mobile-toggle]");
  const boundaryCoachLayout = document.querySelector("[data-boundary-coach-layout]");
  const boundaryCoach = document.querySelector("[data-boundary-coach]");
  const boundaryCoachPanel = document.querySelector("[data-boundary-coach-panel]");
  const boundaryCoachRail = document.querySelector("[data-boundary-coach-rail]");
  const boundaryCoachToggles = document.querySelectorAll("[data-boundary-coach-toggle]");
  const boundaryCoachMobileTrigger = document.querySelector(".peertrain-boundary-coach-mobile-open");
  const desktopBoundaryCoach = window.matchMedia("(min-width: 1200px)");

  const sessionId = app.dataset.sessionId;
  const userId = app.dataset.userId;
  const maxExchanges = Number(app.dataset.maxExchanges) || 0;
  const guidanceStorageKey = `peertrain:guidance-panel:collapsed:user:${userId}`;
  const boundaryCoachLastSeenKey = `peertrain:boundary-panel:last-seen:session:${sessionId}`;

  let currentUserTurns = Number(app.dataset.userTurns) || 0;
  let currentBoundaryScore = Number(app.dataset.boundaryScore) || 0;
  let practicePaused = app.dataset.practicePaused === "true";
  let canSend = app.dataset.canSend === "true";
  let needsOpening = app.dataset.needsOpening === "true";
  let requestPending = false;
  let generatedDraft = null;
  let pendingSend = null;
  // Start expanded on every visit; retain manual toggles only within this page.
  let boundaryCoachCollapsed = false;

  const safeStorageGet = (storage, key) => {
    try {
      return storage.getItem(key);
    } catch (error) {
      return null;
    }
  };

  const safeStorageSet = (storage, key, value) => {
    try {
      storage.setItem(key, value);
    } catch (error) {
      // The interaction still works when browser storage is unavailable.
    }
  };

  const isNearBottom = () => (
    document.documentElement.scrollHeight - (window.scrollY + window.innerHeight) < 180
  );

  const scrollToLatest = (behavior = "smooth") => {
    window.scrollTo({ top: document.documentElement.scrollHeight, behavior });
  };

  const updateJumpToLatest = () => {
    if (!jumpToLatestButton) return;
    jumpToLatestButton.hidden = isNearBottom();
  };

  const autoResizeComposer = () => {
    if (!composer) return;
    composer.style.height = "auto";
    composer.style.height = `${Math.min(composer.scrollHeight, 144)}px`;
  };

  const showError = (message, { retryOpening = false, showReload = true } = {}) => {
    if (!errorBox || !errorText) return;
    errorText.textContent = message;
    if (retryOpeningButton) retryOpeningButton.hidden = practicePaused || !retryOpening;
    if (reloadConversationLink) reloadConversationLink.hidden = !showReload;
    errorBox.hidden = false;
  };

  const clearError = () => {
    if (!errorBox || !errorText) return;
    errorText.textContent = "";
    if (retryOpeningButton) retryOpeningButton.hidden = true;
    if (reloadConversationLink) reloadConversationLink.hidden = false;
    errorBox.hidden = true;
  };

  const showNotice = (message) => {
    if (!noticeBox) return;
    noticeBox.textContent = message || "";
    noticeBox.hidden = !message;
  };

  const setControlsDisabled = (busy) => {
    requestPending = busy;
    const disabled = busy || !canSend || needsOpening;
    if (composer) composer.disabled = disabled;
    if (sendButton) sendButton.disabled = disabled;
    if (testRepliesToggle) testRepliesToggle.disabled = disabled;
    if (finishButton) finishButton.disabled = busy || practicePaused || app.dataset.practicePending === "true";
    actionButtons.forEach((button) => {
      button.disabled = disabled;
    });
    chatForm?.setAttribute("aria-busy", String(busy));
  };

  const showUserMessageTime = (time) => {
    const sentAt = new Date();
    time.dateTime = sentAt.toISOString();
    time.textContent = sentAt.toLocaleTimeString([], {
      hour: "2-digit", minute: "2-digit", hourCycle: "h23",
      timeZone: app.dataset.practiceTimezone || undefined,
    });
  };

  const createOptimisticUserMessage = (content, isGeneratedReply) => {
    const article = document.createElement("article");
    article.className = "peertrain-chat-message peertrain-chat-message-user";
    article.classList.toggle("peertrain-chat-message-pending-user", isGeneratedReply);
    article.dataset.pendingUser = "true";

    const stack = document.createElement("div");
    stack.className = "peertrain-chat-message-stack";
    const bubble = document.createElement("div");
    bubble.className = "peertrain-chat-message-bubble";
    bubble.textContent = content;
    const time = document.createElement("time");
    time.className = "peertrain-chat-message-time";
    if (isGeneratedReply) {
      time.textContent = gettext("Preparing test reply");
    } else {
      showUserMessageTime(time);
    }

    stack.append(bubble, time);
    article.append(stack);
    chatLog?.append(article);
    return article;
  };

  const createPendingAiMessage = (label = gettext("Responding")) => {
    if (!chatLog || !pendingTemplate) return null;
    const fragment = pendingTemplate.content.cloneNode(true);
    const pendingMessage = fragment.querySelector("[data-pending-ai]");
    const pendingLabel = fragment.querySelector("[data-ai-responding-label]");
    if (pendingLabel) pendingLabel.textContent = label;
    chatLog.append(fragment);
    return pendingMessage;
  };

  const updateOptimisticUserMessage = (pendingElement, content) => {
    if (!pendingElement) return;
    const bubble = pendingElement.querySelector(".peertrain-chat-message-bubble");
    const time = pendingElement.querySelector(".peertrain-chat-message-time");
    if (bubble) bubble.textContent = content;
    pendingElement.classList.remove("peertrain-chat-message-pending-user");
    if (time) showUserMessageTime(time);
  };

  const replacePendingWithHtml = (pendingElement, html) => {
    if (!pendingElement || !html) return;
    pendingElement.insertAdjacentHTML("beforebegin", html);
    pendingElement.remove();
  };

  const updateTurnCount = (userTurns) => {
    currentUserTurns = Number(userTurns) || 0;
    app.dataset.userTurns = String(currentUserTurns);
    if (finishButton) {
      finishButton.hidden = currentUserTurns < 1;
      finishButton.dataset.confirmEarly = currentUserTurns < 4 ? "true" : "false";
    }
    if (finishLabel) {
      finishLabel.textContent = gettext("End session");
    }
  };

  const updateBoundaryStatus = (score) => {
    currentBoundaryScore = Number(score) || 0;
    app.dataset.boundaryScore = currentBoundaryScore ? String(currentBoundaryScore) : "";
    const status = document.querySelector("[data-boundary-status]");
    if (!status) return;
    document.querySelectorAll("[data-boundary-compact-status]").forEach((element) => {
      const compactStatus = status.cloneNode(true);
      compactStatus.removeAttribute("data-boundary-status");
      const label = compactStatus.querySelector("span");
      compactStatus.title = label.textContent;
      label.classList.add("visually-hidden");
      element.replaceChildren(compactStatus);
    });
  };

  const boundaryCoachUnreadIndicators = () => (
    document.querySelectorAll("[data-boundary-coach-unread]")
  );

  const updateBoundaryCoachUnread = (hasUnread) => {
    boundaryCoachUnreadIndicators().forEach((indicator) => {
      indicator.hidden = !hasUnread;
    });
  };

  const markBoundaryCoachSeen = () => {
    safeStorageSet(window.localStorage, boundaryCoachLastSeenKey, String(currentUserTurns));
    updateBoundaryCoachUnread(false);
  };

  const refreshBoundaryCoachUnread = () => {
    const lastSeenTurns = Number(safeStorageGet(window.localStorage, boundaryCoachLastSeenKey)) || 0;
    updateBoundaryCoachUnread(currentBoundaryScore > 0 && currentUserTurns > lastSeenTurns);
  };

  const updateBoundaryCoach = (html, boundaryScore) => {
    const currentLiveContent = document.querySelector("[data-boundary-coach-live]");
    if (currentLiveContent && html) {
      currentLiveContent.insertAdjacentHTML("beforebegin", html);
      currentLiveContent.remove();
      const latest = document.querySelector('[data-turn-feedback][open]');
      if (latest && boundaryCoach && !boundaryCoach.classList.contains('is-collapsed')) {
        const scroller = desktopBoundaryCoach.matches ? boundaryCoach : boundaryCoachPanel;
        const headingHeight = boundaryCoach.querySelector('.peertrain-boundary-coach-header')?.getBoundingClientRect().height || 0;
        const statusHeight = boundaryCoach.querySelector('.peertrain-live-overall')?.getBoundingClientRect().height || 0;
        const offset = latest.getBoundingClientRect().top - scroller.getBoundingClientRect().top - headingHeight - statusHeight - 16;
        scroller.scrollTop += offset;
      }
    }
    updateBoundaryStatus(boundaryScore);

    if (boundaryCoachCollapsed) {
      refreshBoundaryCoachUnread();
    } else {
      markBoundaryCoachSeen();
    }
  };

  const setDesktopBoundaryCoachCollapsed = (collapsed, { moveFocus = false } = {}) => {
    if (!boundaryCoach || !boundaryCoachLayout) return;

    boundaryCoach.classList.toggle("is-collapsed", collapsed);
    boundaryCoachLayout.classList.toggle("is-coach-collapsed", collapsed);
    boundaryCoachPanel?.toggleAttribute("inert", collapsed);
    boundaryCoachPanel?.setAttribute("aria-hidden", String(collapsed));
    boundaryCoachRail?.setAttribute("aria-hidden", String(!collapsed));
    boundaryCoachToggles.forEach((toggle) => {
      toggle.setAttribute("aria-expanded", String(!collapsed));
    });
    boundaryCoachMobileTrigger?.setAttribute("aria-expanded", String(!collapsed));

    boundaryCoachCollapsed = collapsed;
    if (collapsed) {
      refreshBoundaryCoachUnread();
    } else {
      markBoundaryCoachSeen();
    }

    if (moveFocus) {
      window.requestAnimationFrame(() => {
        const target = collapsed
          ? boundaryCoach.querySelector(".peertrain-boundary-coach-expand")
          : boundaryCoachPanel?.querySelector("[data-boundary-coach-toggle]");
        target?.focus();
      });
    }
  };

  const syncBoundaryCoachForViewport = () => {
    if (!boundaryCoach || !boundaryCoachLayout) return;
    boundaryCoachMobileTrigger?.removeAttribute("data-bs-toggle");
    boundaryCoachMobileTrigger?.removeAttribute("data-bs-target");
    boundaryCoach.querySelectorAll('[data-bs-dismiss="offcanvas"]').forEach(toggle => { toggle.hidden = true; });
    setDesktopBoundaryCoachCollapsed(boundaryCoachCollapsed);
  };

  const chatRequestError = (message, code = "request_failed", status = 0) => {
    const error = new Error(message);
    error.code = code;
    error.status = status;
    return error;
  };

  const requestChatJson = async (formData) => {
    let response;
    try {
      // A form control named "action" shadows the form.action DOM property.
      const chatEndpoint = app.dataset.chatUrl || chatForm?.getAttribute("action") || window.location.href;
      response = await window.fetch(chatEndpoint, {
        method: "POST",
        body: formData,
        credentials: "same-origin",
        headers: {
          Accept: "application/json",
          "X-Requested-With": "XMLHttpRequest",
        },
      });
    } catch (networkError) {
      throw chatRequestError(
        gettext("The connection was interrupted. Your message was not retried automatically."),
        "network_error",
      );
    }

    const contentType = response.headers.get("content-type") || "";
    const rawBody = await response.text();
    let payload = null;
    if (contentType.includes("application/json")) {
      try {
        payload = JSON.parse(rawBody);
      } catch (parseError) {
        payload = null;
      }
    }

    if (!payload) {
      if (response.redirected || response.url.includes("/login/")) {
        throw chatRequestError(
          gettext("Your login session has expired. Reload the page and sign in again."),
          "authentication_required",
          response.status,
        );
      }
      if (response.status === 403) {
        throw chatRequestError(
          gettext("The security token has expired. Reload the conversation before trying again."),
          "csrf_failed",
          response.status,
        );
      }
      if (response.status === 502 || response.status === 504) {
        throw chatRequestError(
          gettext("The hosted request timed out while waiting for the model. Your message was not retried."),
          "gateway_timeout",
          response.status,
        );
      }
      if (response.status >= 500) {
        throw chatRequestError(
          gettext("The server could not complete this request. Check the PythonAnywhere error log, then try again."),
          "server_error",
          response.status,
        );
      }
      throw chatRequestError(
        gettext("The chat page and server are out of sync. Reload the page after updating and reloading the web app."),
        "protocol_mismatch",
        response.status,
      );
    }

    if (payload.code === 'session_paused') {
      practicePaused = true;
      needsOpening = false;
      canSend = false;
      app.dataset.practicePaused = 'true';
      if (payload.transcript_html) chatLog.innerHTML = payload.transcript_html;
      setControlsDisabled(false);
    }
    if (!response.ok || !payload.ok) {
      if (payload.can_send === false) canSend = false;
      throw chatRequestError(
        payload.error || gettext("The request could not be completed."),
        payload.code || "request_failed",
        response.status,
      );
    }
    return payload;
  };

  const createActionData = (action, fields = {}) => {
    const formData = new FormData(chatForm);
    formData.set("action", action);
    Object.entries(fields).forEach(([key, value]) => formData.set(key, value));
    if (action === "send") {
      if (!pendingSend || pendingSend.content !== fields.content) {
        pendingSend = { content: fields.content, requestId: crypto.randomUUID() };
      }
      formData.set("request_id", pendingSend.requestId);
    }
    return formData;
  };

  const joinedNotices = (...notices) => notices.filter(Boolean).join(" ");

  const applySuccessfulTurn = (payload, pendingUser, pendingAi, notice = "") => {
    pendingSend = null;
    replacePendingWithHtml(pendingUser, payload.user_message_html);
    replacePendingWithHtml(pendingAi, payload.ai_message_html);
    updateTurnCount(payload.user_turns);
    canSend = Boolean(payload.can_send);
    app.dataset.canSend = String(canSend);
    updateBoundaryCoach(payload.boundary_coach_html, payload.boundary_score);
    showNotice(joinedNotices(notice, payload.notice));
    if (!canSend) {
      showNotice(gettext("Maximum exchanges reached. End session to review your feedback."));
    }
  };

  const startRoleplay = async () => {
    if (!chatForm || requestPending || !needsOpening) return;
    clearError();
    showNotice("");
    const pendingAi = createPendingAiMessage(gettext("Joining the conversation"));
    setControlsDisabled(true);
    scrollToLatest("smooth");

    try {
      const payload = await requestChatJson(createActionData("start_roleplay"));
      replacePendingWithHtml(pendingAi, payload.opening_message_html);
      needsOpening = false;
      app.dataset.needsOpening = "false";
      canSend = Boolean(payload.can_send);
      app.dataset.canSend = String(canSend);
      showNotice(payload.notice || "");
      scrollToLatest("smooth");
    } catch (error) {
      pendingAi?.remove();
      console.error("PeerTrain opening request failed", error);
      showError(
        error.message || gettext("The AI help-seeker could not start the conversation."),
        { retryOpening: true },
      );
    } finally {
      setControlsDisabled(false);
      updateJumpToLatest();
      if (!needsOpening && canSend) composer?.focus();
    }
  };

  const sendManualReply = async (content, responseSource = "") => {
    const followLatest = isNearBottom();
    const pendingUser = createOptimisticUserMessage(content, false);
    const pendingAi = createPendingAiMessage();
    if (followLatest) scrollToLatest("smooth");
    setControlsDisabled(true);

    try {
      const fields = { content };
      if (responseSource) fields.generated_response_source = responseSource;
      const payload = await requestChatJson(createActionData("send", fields));
      applySuccessfulTurn(payload, pendingUser, pendingAi);
      if (composer) composer.value = "";
      generatedDraft = null;
      autoResizeComposer();
      if (followLatest) scrollToLatest("smooth");
    } catch (error) {
      pendingUser?.remove();
      pendingAi?.remove();
      console.error("PeerTrain send request failed", error);
      showError(error.message || gettext("The message could not be sent."));
    } finally {
      setControlsDisabled(false);
      updateJumpToLatest();
      if (canSend) composer?.focus();
    }
  };

  const sendQuickReply = async (quality) => {
    const followLatest = isNearBottom();
    const pendingUser = createOptimisticUserMessage(
      quality === "helpful" ? gettext("Preparing a better test reply...") : gettext("Preparing a poor test reply..."),
      true,
    );
    let pendingAi = null;
    let preparedContent = "";
    let preparedSource = "";
    let prepareNotice = "";
    if (followLatest) scrollToLatest("smooth");
    setControlsDisabled(true);

    try {
      const prepared = await requestChatJson(
        createActionData("prepare_auto_reply", { quality }),
      );
      preparedContent = prepared.generated_content;
      preparedSource = prepared.response_source;
      prepareNotice = prepared.notice || "";
      updateOptimisticUserMessage(pendingUser, preparedContent);
      pendingAi = createPendingAiMessage();
      if (followLatest) scrollToLatest("smooth");

      const payload = await requestChatJson(
        createActionData("send", {
          content: preparedContent,
          generated_response_source: preparedSource,
        }),
      );
      applySuccessfulTurn(payload, pendingUser, pendingAi, prepareNotice);
      generatedDraft = null;
      if (composer) composer.value = "";
      autoResizeComposer();
      if (followLatest) scrollToLatest("smooth");
    } catch (error) {
      pendingUser?.remove();
      pendingAi?.remove();
      if (preparedContent && composer) {
        composer.value = preparedContent;
        generatedDraft = { content: preparedContent, source: preparedSource };
        autoResizeComposer();
      }
      console.error("PeerTrain quick reply request failed", error);
      showError(
        preparedContent
          ? gettext("%(error)s The generated test reply has been kept in the message box.").replace("%(error)s", () => error.message)
          : error.message,
      );
    } finally {
      setControlsDisabled(false);
      updateJumpToLatest();
      if (canSend) composer?.focus();
    }
  };

  const sessionDialog = document.querySelector("[data-session-dialog]");
  const completionOverlay = document.querySelector("[data-completion-overlay]");
  const confirmCompletion = document.querySelector("[data-session-confirm]");
  const backToConversation = document.querySelector("[data-session-continue]");
  const closeSessionDialog = document.querySelector("[data-session-close]");
  const leaveAnyway = document.querySelector("[data-session-leave]");
  let completionPending = false;
  let sessionCompleted = false;
  let pendingNavigationUrl = null;
  let navigationApproved = false;

  const protectNavigation = () => !navigationApproved && !sessionCompleted && (currentUserTurns > 0 || (pendingSend && requestPending))
    && app.dataset.sessionStatus === "IN_PROGRESS" && !practicePaused;

  const showSessionDialog = (ending = false) => {
    const earlyEnding = ending && currentUserTurns < 4;
    sessionDialog.dataset.mode = ending ? (earlyEnding ? "early" : "end") : "navigation";
    document.querySelector("[data-session-dialog-title]").textContent = ending
      ? (currentUserTurns < 4 ? gettext("End this session early?") : gettext("End this session?"))
      : gettext("Session in progress");
    const dialogMessage = document.querySelector("[data-session-dialog-message]");
    dialogMessage.textContent = ending
      ? (currentUserTurns < 4
        ? gettext("If you end the practice now, you can still review your conversation, but the feedback may be based on limited evidence.")
        : gettext("If you're sure you've finished your practice, we'll prepare your session review next."))
      : "";
    if (!ending) {
      const emphasis = document.createElement("strong");
      emphasis.className = "peertrain-session-dialog-emphasis";
      emphasis.textContent = gettext("End session");
      const warning = gettext("Your practice session hasn't ended yet. Leaving now may interrupt your session and lose the full session review.\n\nPlease select %(end)s before leaving.");
      const [before, after] = warning.split("%(end)s");
      dialogMessage.replaceChildren(before, emphasis, after);
    }
    confirmCompletion.hidden = !ending;
    leaveAnyway.hidden = ending;
    backToConversation.classList.toggle("peertrain-btn-primary", earlyEnding);
    backToConversation.classList.toggle("peertrain-session-button-outline", !earlyEnding);
    confirmCompletion.classList.toggle("peertrain-btn-primary", !earlyEnding);
    confirmCompletion.classList.toggle("peertrain-session-button-danger-outline", earlyEnding);
    if (!sessionDialog.open) sessionDialog.showModal();
  };

  window.addEventListener("beforeunload", (event) => {
    if (!protectNavigation()) return;
    event.preventDefault();
    event.returnValue = "";
  });

  // Capture links before desktop dropdown and mobile navigation handlers.
  const interceptNavigation = (event) => {
    const link = event.target.closest("a[href]");
    if (!link || completionPending || !protectNavigation()) return;
    const href = link.getAttribute("href");
    if (!href || href.startsWith("#") || link.hasAttribute("download")
      || link.matches("[data-reload-conversation], [data-bs-toggle]")) return;
    const destination = new URL(link.href, window.location.href);
    if (destination.origin !== window.location.origin) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    pendingNavigationUrl = destination.href;
    showSessionDialog();
  };
  document.addEventListener("click", interceptNavigation, true);
  document.addEventListener("auxclick", (event) => {
    if (event.button === 1) interceptNavigation(event);
  }, true);

  window.addEventListener("pageshow", (event) => {
    navigationApproved = false;
    // A browser-history restore must not leave a completed chat frozen under its overlay.
    if (event.persisted && sessionCompleted) window.location.reload();
  });

  const continueSession = () => {
    pendingNavigationUrl = null;
    sessionDialog.close();
  };
  backToConversation.addEventListener("click", continueSession);
  closeSessionDialog.addEventListener("click", continueSession);
  sessionDialog.addEventListener("close", () => { pendingNavigationUrl = null; });
  leaveAnyway.addEventListener("click", () => {
    if (!pendingNavigationUrl || completionPending) return;
    const destination = pendingNavigationUrl;
    navigationApproved = true;
    sessionDialog.close();
    window.location.assign(destination);
  });
  completionOverlay.addEventListener("cancel", (event) => event.preventDefault());

  const completeSession = async () => {
    if (requestPending || completionPending) return;
    // Capture the form before disabling its controls.
    const data = createActionData("finish");
    sessionDialog.close();
    clearError();
    completionPending = true;
    setControlsDisabled(true);
    completionOverlay.showModal();
    try {
      const payload = await requestChatJson(data);
      const reviewUrl = new URL(payload.review_url, window.location.href);
      if (!payload.review_url || reviewUrl.origin !== window.location.origin) {
        throw new Error(gettext("The review address was unavailable. Please try End session again."));
      }
      // Keep the overlay open throughout the review page's server render.
      sessionCompleted = true;
      window.location.assign(reviewUrl.href);
    } catch (error) {
      sessionCompleted = false;
      completionPending = false;
      completionOverlay.close();
      setControlsDisabled(false);
      showError(gettext("We couldn't complete your session. %(error)s You can try End session again.").replace("%(error)s", () => error.message), { showReload: true });
      errorBox?.scrollIntoView({ block: "nearest" });
    }
  };
  confirmCompletion.addEventListener("click", completeSession);

  const handleChatSubmit = async (event) => {
    event.preventDefault();
    if (!chatForm || requestPending) return;

    const submitter = event.submitter || sendButton;
    const action = submitter?.value || "send";
    if (practicePaused) return;
    if (action === "finish") {
      if (currentUserTurns < 1) return;
      if (currentUserTurns >= maxExchanges && maxExchanges > 0) {
        await completeSession();
      } else {
        showSessionDialog(true);
      }
      return;
    }
    if (needsOpening) {
      showError(gettext("Wait for the AI help-seeker to join before replying."), { retryOpening: true });
      return;
    }
    if (!canSend) {
      showError(gettext("Maximum exchanges reached. End session to review your feedback."));
      return;
    }
    clearError();
    showNotice("");

    if (action === "auto_helpful" || action === "auto_unhelpful") {
      await sendQuickReply(action === "auto_helpful" ? "helpful" : "unhelpful");
      return;
    }

    const typedContent = composer?.value.trim() || "";
    if (!typedContent) {
      showError(gettext("Reply could not be empty."), { showReload: false });
      composer?.focus();
      return;
    }
    const generatedSource = (
      generatedDraft && generatedDraft.content === typedContent
        ? generatedDraft.source
        : ""
    );
    await sendManualReply(typedContent, generatedSource);
  };

  if (chatForm) {
    chatForm.addEventListener("submit", handleChatSubmit);
  }

  if (composer) {
    composer.addEventListener("input", () => {
      if (generatedDraft && composer.value.trim() !== generatedDraft.content) {
        generatedDraft = null;
      }
      autoResizeComposer();
    });
    composer.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        if (!requestPending && canSend && !needsOpening) chatForm?.requestSubmit(sendButton);
      }
    });
    autoResizeComposer();
  }

  let feedbackEventQueue = Promise.resolve();
  const logFeedbackToggle = (collapsed) => {
    const data = new FormData();
    data.set('csrfmiddlewaretoken', chatForm.querySelector('[name=csrfmiddlewaretoken]').value);
    data.set('event_type', collapsed ? 'CLOSE' : 'OPEN');
    data.set('trainee_turn_number', String(currentUserTurns));
    // Serialize click requests so server timestamps follow interaction order.
    feedbackEventQueue = feedbackEventQueue.catch(() => {}).then(() => fetch(app.dataset.feedbackEventUrl, {
      method: 'POST', body: data, credentials: 'same-origin', keepalive: true,
    }));
  };

  boundaryCoachMobileTrigger?.addEventListener("click", () => {
    logFeedbackToggle(!boundaryCoachCollapsed);
    setDesktopBoundaryCoachCollapsed(!boundaryCoachCollapsed);
  });
  retryOpeningButton?.addEventListener("click", startRoleplay);

  jumpToLatestButton?.addEventListener("click", () => {
    scrollToLatest("smooth");
    composer?.focus();
  });
  window.addEventListener("scroll", updateJumpToLatest, { passive: true });
  window.addEventListener("resize", updateJumpToLatest, { passive: true });

  if (boundaryCoach) {
    syncBoundaryCoachForViewport();
    boundaryCoachToggles.forEach((toggle) => {
      toggle.addEventListener("click", () => {
        const shouldCollapse = !boundaryCoach.classList.contains("is-collapsed");
        logFeedbackToggle(shouldCollapse);
        setDesktopBoundaryCoachCollapsed(shouldCollapse, { moveFocus: true });
      });
    });
    boundaryCoach.addEventListener("shown.bs.offcanvas", () => {
      boundaryCoachMobileTrigger?.setAttribute("aria-expanded", "true");
      markBoundaryCoachSeen();
    });
    boundaryCoach.addEventListener("hidden.bs.offcanvas", () => {
      boundaryCoachMobileTrigger?.setAttribute("aria-expanded", "false");
      if (!desktopBoundaryCoach.matches) boundaryCoachMobileTrigger?.focus();
    });
    desktopBoundaryCoach.addEventListener("change", syncBoundaryCoachForViewport);
  }

  if (guidanceSidebar) {
    const setGuidanceCollapsed = (collapsed) => {
      guidanceSidebar.classList.toggle("is-collapsed", collapsed);
      boundaryCoachLayout?.classList.toggle("is-guidance-collapsed", collapsed);
      guidanceToggles.forEach((toggle) => toggle.setAttribute("aria-expanded", String(!collapsed)));
      safeStorageSet(window.localStorage, guidanceStorageKey, collapsed ? "1" : "0");
    };
    setGuidanceCollapsed(safeStorageGet(window.localStorage, guidanceStorageKey) === "1");
    guidanceToggles.forEach((toggle) => {
      toggle.addEventListener("click", () => {
        if (!window.matchMedia("(min-width: 992px)").matches) {
          guidanceSidebar.classList.remove("is-mobile-open");
          guidanceMobileToggle?.setAttribute("aria-expanded", "false");
          guidanceMobileToggle?.focus();
          return;
        }
        setGuidanceCollapsed(!guidanceSidebar.classList.contains("is-collapsed"));
      });
    });
    guidanceMobileToggle?.addEventListener("click", () => {
      const isOpen = guidanceSidebar.classList.toggle("is-mobile-open");
      guidanceMobileToggle.setAttribute("aria-expanded", String(isOpen));
    });
    document.addEventListener("keydown", (event) => {
      if (event.key !== "Escape" || !guidanceSidebar.classList.contains("is-mobile-open")) return;
      guidanceSidebar.classList.remove("is-mobile-open");
      guidanceMobileToggle?.setAttribute("aria-expanded", "false");
      guidanceMobileToggle?.focus();
    });
  }

  setControlsDisabled(false);
  window.requestAnimationFrame(() => {
    scrollToLatest("auto");
    updateJumpToLatest();
    const personaForm = document.querySelector("[data-persona-form]");
    if (personaForm) {
      const personaSwitch = document.getElementById("student-mode");
      const personaDescription = document.getElementById("persona-description");
      const updatePersonaDescription = () => {
        personaDescription.textContent = personaSwitch.checked
          ? gettext("Current help-seeker: University peer support service user")
          : gettext("Current help-seeker: Peer support community member");
      };
      personaSwitch.addEventListener("change", updatePersonaDescription);
      updatePersonaDescription();
      const modal = new bootstrap.Modal(document.getElementById("persona-selection"));
      modal.show();
      personaForm.addEventListener("submit", async (event) => {
        event.preventDefault();
        const button = personaForm.querySelector("button[type=submit]");
        button.disabled = true;
        try {
          const data = createActionData("select_persona");
          data.set("persona", document.getElementById("student-mode").checked ? "student" : "pso");
          const character = await requestChatJson(data);
          updateBoundaryCoach(character.boundary_coach_html, 0);
          document.querySelector("[data-practice-guidance]").innerHTML = character.guidance_html;
          pendingTemplate.content.querySelector(".peertrain-chat-speaker").textContent = character.name;
          pendingTemplate.content.querySelector(".peertrain-ai-avatar").src = character.portrait;
          modal.hide();
          await startRoleplay();
        } catch (error) {
          const errorBox = personaForm.querySelector("[data-persona-error]");
          errorBox.textContent = error.message;
          errorBox.hidden = false;
          button.disabled = false;
        }
      });
    } else if (needsOpening) window.setTimeout(startRoleplay, 80);
  });
})();
