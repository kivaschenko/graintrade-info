async function createOffer() {
  const payload = {
    title: document.getElementById('title').value,
    description: document.getElementById('description').value,
    offer_type: document.getElementById('offer_type').value,
    category: document.getElementById('category').value,
    price: document.getElementById('price').value,
    currency: document.getElementById('currency').value,
    amount: document.getElementById('amount').value,
    measure: document.getElementById('measure').value,
    terms_delivery: document.getElementById('terms_delivery').value,
    country: document.getElementById('country').value,
    region: document.getElementById('region').value,
    latitude: document.getElementById('latitude').value || null,
    longitude: document.getElementById('longitude').value || null,
    source: 'web'
  };

  const response = await fetch('/api/offers/', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const data = await response.json();
  const status = document.getElementById('create-status');
  if (response.ok) {
    status.innerHTML = `Created: <a href="/offers/${data.offer.slug}/">${data.offer.slug}</a>`;
  } else {
    status.textContent = data.error || 'Unable to create offer';
  }
}

async function searchOffers() {
  const params = new URLSearchParams();
  ['q','category','offer_type','country','region','min_price','max_price'].forEach((key) => {
    const el = document.getElementById(key);
    if (el && el.value) params.append(key, el.value);
  });

  const response = await fetch(`/api/offers/?${params.toString()}`);
  const data = await response.json();
  const container = document.getElementById('results');
  container.innerHTML = '';
  (data.items || []).forEach((item) => {
    const card = document.createElement('a');
    card.className = 'card';
    card.href = `/offers/${item.slug}/`;
    card.innerHTML = `<h3>${item.title}</h3><p>${item.description || ''}</p><p><b>${item.price} ${item.currency}</b> · ${item.country}</p>`;
    container.appendChild(card);
  });
}
