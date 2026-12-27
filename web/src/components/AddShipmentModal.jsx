import React, { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import './AddShipmentModal.css';

const API_BASE = import.meta.env.VITE_API_URL || '';

const INITIAL_FORM = {
  origin: '',
  destination: '',
  commodity: 'GENERAL',
  priority: 'STANDARD',
  truckId: '',
  organization: '',
};

export default function AddShipmentModal({ isOpen, onClose, onCreated }) {
  const [formData, setFormData] = useState(INITIAL_FORM);
  const [hubs, setHubs] = useState([]);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!isOpen) return;
    let active = true;
    fetch(`${API_BASE}/api/v1/routing/hubs`)
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (active && data?.hubs) setHubs(data.hubs);
      })
      .catch(() => {});
    return () => { active = false; };
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen) return;
    const onKeyDown = (e) => {
      if (e.key === 'Escape') onClose?.();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  const handleSubmit = async (e) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);

    try {
      const originHub = hubs.find(
        (h) => h.name.toLowerCase() === formData.origin.trim().toLowerCase(),
      );
      const destHub = hubs.find(
        (h) => h.name.toLowerCase() === formData.destination.trim().toLowerCase(),
      );

      const res = await fetch(`${API_BASE}/api/v1/routing/trips`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          origin_name: formData.origin.trim(),
          dest_name: formData.destination.trim(),
          commodity_type: formData.commodity,
          priority_level: formData.priority,
          license_plate: formData.truckId.trim().toUpperCase(),
          organization: formData.organization.trim() || null,
          origin_lat: originHub?.lat ?? null,
          origin_lng: originHub?.lng ?? null,
          dest_lat: destHub?.lat ?? null,
          dest_lng: destHub?.lng ?? null,
        }),
      });

      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.detail || `Failed to deploy shipment (${res.status})`);
      }

      const created = await res.json();
      setFormData(INITIAL_FORM);
      onCreated?.(created);
      onClose();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  return createPortal(
    <div className="modal-overlay">
      <div className="modal-backdrop" onClick={onClose}></div>
      <div className="modal-content" role="dialog" aria-modal="true" aria-label="Create New Shipment">
        <div className="modal-header">
          <h2>Create New Shipment</h2>
          <button className="modal-close" onClick={onClose} aria-label="Close">✕</button>
        </div>

        <form onSubmit={handleSubmit} className="modal-form">
          {error && (
            <div style={{
              background: 'rgba(239, 68, 68, 0.14)',
              border: '1px solid rgba(239, 68, 68, 0.45)',
              color: '#fca5a5',
              padding: '10px 12px',
              borderRadius: '8px',
              fontSize: '13px',
            }}>
              {error}
            </div>
          )}

          <datalist id="india-hub-list">
            {hubs.map((h) => (
              <option key={h.id} value={h.name} />
            ))}
          </datalist>

          <div className="form-group">
            <label>Origin Hub</label>
            <div className="input-wrapper">
              <span className="input-icon">📍</span>
              <input
                type="text"
                list="india-hub-list"
                required
                placeholder="e.g., Delhi NCR Hub"
                value={formData.origin}
                onChange={(e) => setFormData({ ...formData, origin: e.target.value })}
              />
            </div>
          </div>

          <div className="form-group">
            <label>Destination Hub</label>
            <div className="input-wrapper">
              <span className="input-icon">🏁</span>
              <input
                type="text"
                list="india-hub-list"
                required
                placeholder="e.g., Mumbai JNPT Hub"
                value={formData.destination}
                onChange={(e) => setFormData({ ...formData, destination: e.target.value })}
              />
            </div>
          </div>

          <div className="form-row">
            <div className="form-group">
              <label>Commodity Type</label>
              <select
                value={formData.commodity}
                onChange={(e) => setFormData({ ...formData, commodity: e.target.value })}
              >
                <option value="GENERAL">📦 General Goods</option>
                <option value="MEDICINE">💊 Medical Supplies</option>
                <option value="FOOD_GRAINS">🌾 Food Grains</option>
                <option value="FUEL">⛽ Fuel</option>
              </select>
            </div>

            <div className="form-group">
              <label>Priority</label>
              <select
                value={formData.priority}
                onChange={(e) => setFormData({ ...formData, priority: e.target.value })}
                className={`priority-select ${formData.priority.toLowerCase()}`}
              >
                <option value="STANDARD">Standard</option>
                <option value="HIGH_PRIORITY">High Priority</option>
                <option value="EMERGENCY">Emergency</option>
              </select>
            </div>
          </div>

          <div className="form-row">
            <div className="form-group">
              <label>Assign Vehicle Plate</label>
              <div className="input-wrapper">
                <span className="input-icon">🚛</span>
                <input
                  type="text"
                  required
                  placeholder="e.g., AS-01-X-1234"
                  value={formData.truckId}
                  onChange={(e) => setFormData({ ...formData, truckId: e.target.value })}
                />
              </div>
            </div>

            <div className="form-group">
              <label>Organization</label>
              <div className="input-wrapper">
                <span className="input-icon">🏢</span>
                <input
                  type="text"
                  placeholder="e.g., FCI / NDRF"
                  value={formData.organization}
                  onChange={(e) => setFormData({ ...formData, organization: e.target.value })}
                />
              </div>
            </div>
          </div>

          <div className="modal-footer">
            <button type="button" className="btn-secondary" onClick={onClose} disabled={submitting}>
              Cancel
            </button>
            <button type="submit" className="btn-primary" disabled={submitting}>
              {submitting ? 'Deploying…' : 'Deploy Shipment'}
            </button>
          </div>
        </form>
      </div>
    </div>,
    document.body
  );
}
