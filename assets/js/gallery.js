/* Photo grid: choose row breaks so every row, including the last, fills the full
   width at close to the --row height in main.css. Without it, CSS wraps the rows. */
(function() {
	var grid = document.querySelector('.photo-grid'),
		links = grid ? Array.prototype.slice.call(grid.querySelectorAll('a')) : [],
		lastWidth = 0;

	if (!links.length || !window.ResizeObserver)
		return;

	var ratios = links.map(function(link) {
		return parseFloat(link.style.getPropertyValue('--ratio'));
	});

	function layout() {
		var width = grid.getBoundingClientRect().width;
		if (!width || width === lastWidth)
			return;
		lastWidth = width;

		var style = getComputedStyle(grid),
			target = parseFloat(style.getPropertyValue('--row')),
			gap = parseFloat(style.columnGap) || 0,
			best = [{ cost: 0 }]; // best[i]: cheapest way to lay out the first i photos

		for (var end = 1; end <= links.length; end++) {
			best[end] = { cost: Infinity };
			for (var start = end - 1, sum = 0; start >= 0; start--) {
				sum += ratios[start];
				var height = (width - gap * (end - start - 1)) / sum;
				if (height < target / 3 && start < end - 1)
					break;
				var cost = best[start].cost + Math.pow(height / target - 1, 2);
				if (cost < best[end].cost)
					best[end] = { cost: cost, start: start, height: height };
			}
		}

		for (var i = links.length; i > 0; i = best[i].start) {
			for (var j = best[i].start; j < i; j++) {
				// Slightly narrow, then grown to fit, so rounding never wraps a row early.
				links[j].style.flex = ratios[j] * 100 + ' 1 ' + (ratios[j] * best[i].height - 0.5) + 'px';
				links[j].style.maxWidth = 'none';
			}
		}
	}

	layout();
	new ResizeObserver(layout).observe(grid);
})();

/* Photo viewer for the misc page. Without it, thumbnails just link to the large photo. */
(function() {
	var links = Array.prototype.slice.call(document.querySelectorAll('.photo-grid a')),
		viewer = document.getElementById('photo-viewer');

	if (!links.length || !viewer || !viewer.showModal)
		return;

	var img = viewer.querySelector('img'),
		caption = viewer.querySelector('figcaption'),
		current = 0,
		touchX = null;

	function show(i) {
		current = (i + links.length) % links.length;
		var link = links[current];
		img.removeAttribute('src'); // don't leave the previous photo up while loading
		img.src = link.href;
		img.alt = link.querySelector('img').alt;
		caption.textContent = link.dataset.caption;
		// Preload the next one.
		new Image().src = links[(current + 1) % links.length].href;
	}

	links.forEach(function(link, i) {
		link.addEventListener('click', function(e) {
			if (e.metaKey || e.ctrlKey || e.shiftKey)
				return;
			e.preventDefault();
			show(i);
			viewer.showModal();
		});
	});

	viewer.classList.toggle('single', links.length < 2);

	viewer.addEventListener('click', function(e) {
		var button = e.target.closest('button');
		if (button && button.dataset.step)
			show(current + Number(button.dataset.step));
		else if (e.target !== img && e.target !== caption)
			viewer.close();
	});

	viewer.addEventListener('keydown', function(e) {
		if (e.key === 'ArrowLeft') show(current - 1);
		if (e.key === 'ArrowRight') show(current + 1);
	});

	viewer.addEventListener('touchstart', function(e) {
		touchX = e.touches.length === 1 ? e.touches[0].clientX : null;
	}, { passive: true });

	viewer.addEventListener('touchend', function(e) {
		if (touchX === null) return;
		var dx = e.changedTouches[0].clientX - touchX;
		touchX = null;
		if (Math.abs(dx) > 50) show(current + (dx < 0 ? 1 : -1));
	});
})();
