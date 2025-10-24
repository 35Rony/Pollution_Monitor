// API Configuration
const API_BASE_URL = 'http://localhost:5000/api';
let authToken = null;

// Helper function for API calls
async function apiCall(endpoint, options = {}) {
    const url = `${API_BASE_URL}${endpoint}`;
    const headers = {
        'Content-Type': 'application/json',
        ...options.headers
    };
    
    if (authToken) {
        headers['Authorization'] = `Bearer ${authToken}`;
    }
    
    try {
        const response = await fetch(url, { ...options, headers });
        if (!response.ok) {
            throw new Error(`HTTP error! status: ${response.status}`);
        }
        return await response.json();
    } catch (error) {
        console.error('API call failed:', error);
        throw error;
    }
}
// Simulated sensor locations in Nairobi
const sensorLocations = [
    { name: "CBD Central", lat: -1.2864, lng: 36.8172, aqi: 145 },
    { name: "Westlands", lat: -1.2676, lng: 36.8070, aqi: 78 },
    { name: "Eastleigh", lat: -1.2833, lng: 36.8500, aqi: 132 },
    { name: "Karen", lat: -1.3197, lng: 36.7075, aqi: 45 },
    { name: "Kilimani", lat: -1.2921, lng: 36.7833, aqi: 89 },
    { name: "Industrial Area", lat: -1.3167, lng: 36.8500, aqi: 168 },
    { name: "Parklands", lat: -1.2643, lng: 36.8233, aqi: 95 },
    { name: "Kasarani", lat: -1.2167, lng: 36.9000, aqi: 112 }
];

// Initialize map
const map = L.map('map').setView([-1.2864, 36.8172], 12);
L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '© OpenStreetMap contributors'
}).addTo(map);

// Add markers with color coding
function getMarkerColor(aqi) {
    if (aqi <= 50) return '#10b981';
    if (aqi <= 100) return '#f59e0b';
    if (aqi <= 150) return '#ef4444';
    return '#7f1d1d';
}

sensorLocations.forEach(sensor => {
    const color = getMarkerColor(sensor.aqi);
    const marker = L.circleMarker([sensor.lat, sensor.lng], {
        radius: 12,
        fillColor: color,
        color: '#fff',
        weight: 2,
        opacity: 1,
        fillOpacity: 0.8
    }).addTo(map);

    marker.bindPopup(`
        <strong>${sensor.name}</strong><br>
        AQI: ${sensor.aqi}<br>
        Status: ${getAQIStatus(sensor.aqi)}
    `);
});

// Get AQI status
function getAQIStatus(aqi) {
    if (aqi <= 50) return 'Good';
    if (aqi <= 100) return 'Moderate';
    if (aqi <= 150) return 'Unhealthy for Sensitive Groups';
    if (aqi <= 200) return 'Unhealthy';
    return 'Hazardous';
}

// Update dashboard metrics
function updateMetrics() {
    const currentAQI = 128;
    const pm25 = 45.3;
    const co2 = 412;
    
    document.getElementById('aqiValue').textContent = currentAQI;
    document.getElementById('pm25Value').textContent = pm25.toFixed(1);
    document.getElementById('co2Value').textContent = co2;
    document.getElementById('sensorCount').textContent = sensorLocations.length + '/8';

    const statusEl = document.getElementById('aqiStatus');
    const status = getAQIStatus(currentAQI);
    statusEl.textContent = status;
    
    if (currentAQI <= 50) statusEl.className = 'metric-status status-good';
    else if (currentAQI <= 100) statusEl.className = 'metric-status status-moderate';
    else if (currentAQI <= 150) statusEl.className = 'metric-status status-unhealthy';
    else statusEl.className = 'metric-status status-hazardous';

    // Show alert if AQI is high
    if (currentAQI > 100) {
        document.getElementById('alertBanner').classList.add('show');
    }

    // Update predictions
    document.getElementById('pred6h').textContent = Math.round(currentAQI * 0.95);
    document.getElementById('pred12h').textContent = Math.round(currentAQI * 0.88);
    document.getElementById('pred18h').textContent = Math.round(currentAQI * 0.82);
    document.getElementById('pred24h').textContent = Math.round(currentAQI * 0.75);

    // Update timestamp
    document.getElementById('lastUpdate').textContent = new Date().toLocaleTimeString();
}

// Initialize chart
const ctx = document.getElementById('trendChart').getContext('2d');
const hours = [];
const aqiData = [];

for (let i = 23; i >= 0; i--) {
    const date = new Date();
    date.setHours(date.getHours() - i);
    hours.push(date.getHours() + ':00');
    aqiData.push(Math.round(80 + Math.random() * 70 + Math.sin(i / 4) * 30));
}

const chart = new Chart(ctx, {
    type: 'line',
    data: {
        labels: hours,
        datasets: [{
            label: 'Air Quality Index',
            data: aqiData,
            borderColor: '#2563eb',
            backgroundColor: 'rgba(37, 99, 235, 0.1)',
            tension: 0.4,
            fill: true,
            pointRadius: 3,
            pointHoverRadius: 6
        }]
    },
    options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
            legend: {
                display: true,
                position: 'top'
            }
        },
        scales: {
            y: {
                beginAtZero: false,
                min: 0,
                max: 200,
                grid: {
                    color: 'rgba(0, 0, 0, 0.05)'
                }
            },
            x: {
                grid: {
                    display: false
                }
            }
        }
    }
});

// Form submission
async function submitFeedback(e) {
    e.preventDefault();
    
    const formData = {
        location: document.getElementById('location').value,
        concern_type: document.getElementById('concern').value,
        description: document.getElementById('description').value,
        email: document.getElementById('email').value
    };

    try {
        const result = await apiCall('/reports', {
            method: 'POST',
            body: JSON.stringify(formData)
        });
        
        showToast('Report submitted successfully! Reference ID: ' + result.report_id);
        document.getElementById('feedbackForm').reset();
    } catch (error) {
        showToast('Error submitting report. Please try again.');
    }
}

// Show toast notification
function showToast(message) {
    const toast = document.getElementById('toast');
    toast.textContent = message;
    toast.classList.add('show');
    
    setTimeout(() => {
        toast.classList.remove('show');
    }, 4000);
}

// Auth modal (placeholder)
function showAuthModal() {
    alert('Authentication system: This would connect to a secure backend authentication service for environmental officials to access sensor management and reporting tools.');
}

// Initialize dashboard
updateMetrics();

// Simulate real-time updates every 30 seconds
setInterval(() => {
    updateMetrics();
    
    // Update chart with new data point
    const newAQI = Math.round(80 + Math.random() * 70);
    chart.data.labels.push(new Date().getHours() + ':' + new Date().getMinutes());
    chart.data.datasets[0].data.push(newAQI);
    
    if (chart.data.labels.length > 24) {
        chart.data.labels.shift();
        chart.data.datasets[0].data.shift();
    }
    
    chart.update();
}, 30000);