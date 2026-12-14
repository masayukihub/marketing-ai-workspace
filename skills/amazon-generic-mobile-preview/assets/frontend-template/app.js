(() => {
  const find = selector => document.querySelector(selector);
  const strip = find('.gallery-scroll');
  const images = [...strip.querySelectorAll('[data-gallery]')];
  const dots = [...document.querySelectorAll('[data-go]')];
  const rail = find('.dots');
  const behavior = matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth';
  let current = 0;
  let settle;

  function mark(index) {
    current = index;
    find('#number').textContent = index + 1;
    dots.forEach((dot, i) => dot.setAttribute('aria-current', i === index));
    if (dots.length) {
      const dot = dots[index];
      rail.scrollTo({left: (index + .5) * dot.offsetWidth - rail.clientWidth / 2, behavior});
    }
  }
  function go(index) {
    mark(index);
    strip.scrollTo({left: current * strip.clientWidth, behavior});
  }
  dots.forEach((dot, i) => dot.addEventListener('click', () => go(i)));
  strip.addEventListener('scroll', () => {
    clearTimeout(settle);
    settle = setTimeout(() => {
      const index = Math.round(strip.scrollLeft / strip.clientWidth);
      if (images[index]) mark(index);
    }, 100);
  });
  window.addEventListener('resize', () => { strip.scrollLeft = current * strip.clientWidth; });

  const dialog = find('dialog');
  const viewer = find('.viewer');
  function zoom(active) {
    viewer.classList.toggle('zoomed', active);
    find('#zoom').textContent = active ? '元のサイズ' : '2倍に拡大';
    viewer.scrollLeft = (viewer.scrollWidth - viewer.clientWidth) / 2;
    viewer.scrollTop = (viewer.scrollHeight - viewer.clientHeight) / 2;
  }
  function setImage(image) {
    if (viewer.replaceChildren) {
      viewer.replaceChildren(...(image ? [image] : []));
    } else {
      viewer.textContent = '';
      if (image) viewer.appendChild(image);
    }
  }
  function enlarge(image) {
    const copy = new Image();
    copy.alt = image.alt;
    copy.src = image.src;
    setImage(copy);
    dialog.showModal();
    zoom(false);
  }
  images.forEach(image => image.addEventListener('click', () => enlarge(image)));
  find('#enlarge').addEventListener('click', () => enlarge(images[current]));
  find('#close').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => setImage());
  for (const target of [viewer, find('#zoom')]) {
    target.addEventListener('click', () => zoom(!viewer.classList.contains('zoomed')));
  }

  const styles = document.querySelectorAll('[data-style]');
  const status = find('[role=status]');
  const notice = status.textContent;
  for (const button of styles) {
    button.disabled = false;
    button.addEventListener('click', () => {
      styles.forEach(item => item.setAttribute('aria-pressed', item === button));
      status.textContent = notice;
    });
  }
  for (const button of document.querySelectorAll('[data-buy]')) {
    button.disabled = false;
    button.addEventListener('click', () => {
      status.textContent = button.dataset.buy === 'cart'
        ? 'プレビューのため、カートには追加されません。'
        : '購入のプレビューです。注文は確定していません。';
    });
  }
  document.querySelector('.phone').classList.add('ready');
})();
