() => {
  const pane =
    document.querySelector('[data-qa="threads_flexpane"]') ||
    document.querySelector('[role="complementary"]') ||
    document;
  const containers = Array.from(pane.querySelectorAll('[data-qa="message_container"]'));
  const messages = containers
    .map((el) => {
      const link = el.querySelector('a[href*="/archives/"]');
      const textEl = el.querySelector('[data-qa="message-text"]');
      const senderEl = el.querySelector('[data-qa="message_sender_name"], [data-qa="message_sender"]');
      return {
        user: senderEl?.innerText?.trim() || '',
        datetime: link?.innerText?.trim() || '',
        permalink: link?.href || '',
        text: textEl?.innerText?.trim() || '',
        root: el.className.includes('thread_message--root'),
      };
    })
    .filter((message) => message.permalink && message.text);

  return {
    source: 'chrome_dom',
    location: location.href,
    captured_at: new Date().toISOString(),
    messages,
  };
}
