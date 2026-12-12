(() => {
  const gettext = window.gettext || (message => message);
  const accordionButtons = [...document.querySelectorAll('[data-review-toggle]')];
  const setExpanded = (button, expanded) => {
    const section = button.closest('section');
    const content = document.getElementById(button.getAttribute('aria-controls'));
    button.setAttribute('aria-expanded', String(expanded));
    content.hidden = !expanded;
    section.toggleAttribute('data-collapsed', !expanded);
  };
  accordionButtons.forEach(button => {
    button.addEventListener('click', () => {
      const expanded = button.getAttribute('aria-expanded') === 'true';
      if (expanded) {
        accordionButtons.filter(other => other !== button).forEach(other => setExpanded(other, true));
      }
      setExpanded(button, !expanded);
    });
  });
  const transcript = document.querySelector('#review-transcript');
  let highlightTimer;
  document.querySelectorAll('[data-alternative-turn]').forEach(button => {
    button.addEventListener('click', () => {
      const card = transcript?.querySelector(`[data-alternative-card-turn="${button.dataset.alternativeTurn}"]`);
      if (!card) return;
      clearTimeout(highlightTimer);
      transcript.querySelectorAll('.review-alternative-highlight').forEach(item => item.classList.remove('review-alternative-highlight'));
      const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      const top = transcript.scrollTop + card.getBoundingClientRect().top
        - transcript.getBoundingClientRect().top - transcript.clientTop
        - Math.max(16, (transcript.clientHeight - card.offsetHeight) / 2);
      card.focus({ preventScroll: true });
      transcript.scrollTo({ top: Math.max(0, top), behavior: reducedMotion ? 'instant' : 'smooth' });
      card.classList.add('review-alternative-highlight');
      highlightTimer = setTimeout(() => card.classList.remove('review-alternative-highlight'), 1800);
    });
  });
  const notesForm = document.querySelector('[data-notes-form]');
  const chatForm = document.querySelector('[data-reflection-form]');
  if (!notesForm || !chatForm) return;
  const notes = notesForm.querySelector('textarea');
  const status = document.querySelector('[data-notes-status]');
  const log = document.querySelector('[data-reflection-log]');
  const avatar = log.querySelector('img').src;
  let savedNotes = notes.value;
  let chatPending = false;
  const input = chatForm.querySelector('textarea');
  const resizeInput = () => {
    input.style.height = '0px';
    const height = Math.min(130, Math.max(44, input.scrollHeight + 2));
    input.style.height = `${height}px`;
    input.style.overflowY = input.scrollHeight > 128 ? 'auto' : 'hidden';
  };
  const tabs = [...document.querySelectorAll('[data-reflection-tab]')];
  const selectTab = tab => {
    tabs.forEach(candidate => {
      const selected = candidate === tab;
      candidate.setAttribute('aria-selected', String(selected));
      candidate.tabIndex = selected ? 0 : -1;
      document.getElementById(candidate.getAttribute('aria-controls')).hidden = !selected;
    });
    // Re-measure a draft after its composer becomes visible again.
    if (tab.id === 'reflect-ai-tab') resizeInput();
  };
  tabs.forEach((tab, index) => {
    tab.addEventListener('click', () => selectTab(tab));
    tab.addEventListener('keydown', event => {
      let next;
      if (event.key === 'ArrowRight') next = (index + 1) % tabs.length;
      else if (event.key === 'ArrowLeft') next = (index - 1 + tabs.length) % tabs.length;
      else if (event.key === 'Home') next = 0;
      else if (event.key === 'End') next = tabs.length - 1;
      else return;
      event.preventDefault();
      selectTab(tabs[next]);
      tabs[next].focus();
    });
  });
  input.addEventListener('input', resizeInput);
  input.addEventListener('keydown', event => {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      if (!chatPending) chatForm.requestSubmit();
    }
  });
  const messageNode = (sender, text) => {
    const article = document.createElement('article');
    article.className = `peertrain-chat-message peertrain-chat-message-${sender === 'AI' ? 'ai' : 'user'}`;
    if (sender === 'AI') {
      const image = document.createElement('img');
      image.src = avatar; image.alt = gettext('Reflection AI'); image.className = 'reflection-avatar'; article.append(image);
    }
    const bubble = document.createElement('div');
    bubble.className = 'peertrain-chat-message-bubble'; bubble.textContent = text;
    bubble.style.whiteSpace = 'pre-wrap'; article.append(bubble);
    return article;
  };
  window.addEventListener('beforeunload', event => {
    if (notes.value === savedNotes) return;
    event.preventDefault(); event.returnValue = '';
  });
  notes.addEventListener('input', () => { status.textContent = ''; status.classList.remove('is-saved'); });
  const post = async (form, formData = new FormData(form)) => {
    let response;
    try {
      response = await fetch(form.getAttribute('action'), {
        method: 'POST', body: formData, credentials: 'same-origin',
        headers: { Accept: 'application/json', 'X-Requested-With': 'XMLHttpRequest' },
      });
    } catch (error) {
      if (document.documentElement.lang !== 'zh-hans') throw error;
      throw new Error(gettext('The request could not be completed. Please reload and try again.'));
    }
    let data;
    try { data = await response.json(); }
    catch { throw new Error(gettext('The request could not be completed. Please reload and try again.')); }
    if (!response.ok || !data.ok) {
      const error = new Error(data.error || gettext('Please try again.'));
      error.data = data;
      throw error;
    }
    return data;
  };
  notesForm.addEventListener('submit', async event => {
    event.preventDefault();
    const submitted = notes.value;
    const button = notesForm.querySelector('button'); button.disabled = true;
    status.classList.remove('is-saved');
    try {
      await post(notesForm); savedNotes = submitted;
      status.textContent = notes.value === submitted ? gettext('Saved') : gettext('Unsaved changes');
      if (notes.value === submitted) {
        const icon = document.createElement('i'); icon.className = 'bi bi-check-circle'; icon.setAttribute('aria-hidden', 'true');
        status.prepend(icon); status.classList.add('is-saved');
      }
    } catch (error) { status.textContent = error.message; }
    finally { button.disabled = false; }
  });
  chatForm.addEventListener('submit', async event => {
    event.preventDefault();
    if (chatPending || !input.value.trim()) return;
    chatPending = true;
    const button = chatForm.querySelector('button');
    const errorBox = document.querySelector('[data-reflection-error]');
    button.disabled = true; input.readOnly = true; errorBox.textContent = '';
    const content = input.value;
    const data = new FormData(chatForm);
    const pendingUser = messageNode('USER', content);
    const pendingAi = messageNode('AI', '');
    pendingAi.classList.add('reflection-pending');
    const pendingBubble = pendingAi.querySelector('.peertrain-chat-message-bubble');
    for (let index = 0; index < 3; index += 1) {
      const dot = document.createElement('span'); dot.className = 'peertrain-typing-dot'; dot.setAttribute('aria-hidden', 'true'); pendingBubble.append(dot);
    }
    const label = document.createElement('span'); label.textContent = gettext('Responding'); pendingBubble.append(label);
    log.append(pendingUser, pendingAi); log.setAttribute('aria-busy', 'true');
    input.value = ''; resizeInput(); log.scrollTop = log.scrollHeight;
    try {
      const response = await post(chatForm, data);
      log.replaceChildren();
      response.messages.forEach(message => {
        log.append(messageNode(message.sender_type, message.content));
      });
      input.value = ''; chatForm.querySelector('[name=request_id]').value = crypto.randomUUID();
      log.scrollTop = log.scrollHeight;
    } catch (error) {
      errorBox.textContent = error.message;
      if (error.data?.code === 'reflection_attention') {
        log.replaceChildren();
        error.data.messages.forEach(message => log.append(messageNode(message.sender_type, message.content)));
        chatForm.querySelector('fieldset').disabled = true;
        input.value = '';
      } else input.value = content;
    }
    finally {
      pendingUser.remove(); pendingAi.remove(); log.removeAttribute('aria-busy');
      button.disabled = false; input.readOnly = false; chatPending = false;
      if (!chatForm.closest('[role="tabpanel"]').hidden) { resizeInput(); input.focus(); }
    }
  });
  resizeInput();
  log.scrollTop = log.scrollHeight;
})();
