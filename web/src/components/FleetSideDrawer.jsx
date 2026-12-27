/**
 * FleetSideDrawer — Left panel (logistics mockup style)
 * Search bar → Add Shipment → Active trip cards (selected = orange)
 * Incident feed embedded below
 */
import { useState, useMemo } from 'react';

import AddShipmentModal from './AddShipmentModal';
import { ReportIncidentModal } from './ReportIncidentModal';
import * as turf from '@turf/turf';

const COMMODITY_ICONS = {
  MEDICINE: '💊',
  FOOD_GRAINS: '🌾',
  FUEL: '⛽',
  GENERAL: '📦',
};

const PRIORITY_CONFIG = {
  EMERGENCY: { label: 'Emergency', class: 'tag-emergency', order: 0 },
  HIGH_PRIORITY: { label: 'High', class: 'tag-high', order: 1 },
  STANDARD: { label: 'On The Way', class: 'tag-standard', order: 2 },
};

const INCIDENT_EMOJI = {
  flood: '🌊',
  landslide: '⛰️',
  road_damage: '🚧',
  bridge_collapse: '🌉',
};

function timeAgo(dateStr) {
  if (!dateStr) return '—';
  const diff = Date.now() - new Date(dateStr).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return 'Just now';
  if (mins < 60) return `${mins}m ago`;
  return `${Math.floor(mins / 60)}h ago`;
}

const API_BASE = import.meta.env.VITE_API_URL || '';

export function FleetSideDrawer({
  fleetData,
  loading,
  selectedTripId,
  onSelectTrip,
  incidents = [],
  onIncidentFlyTo,
  onIncidentResolved,
  mapCenter,
  hazardData,
  onShipmentCreated,
  onAlertDispatched,
}) {
  const [search, setSearch] = useState('');
  const [tripFilter, setTripFilter] = useState('ALL');
  const [isAddModalOpen, setIsAddModalOpen] = useState(false);
  const [isCollapsed, setIsCollapsed] = useState(false);
  const [showReportModal, setShowReportModal] = useState(false);
  const [showAllIncidents, setShowAllIncidents] = useState(false);
  const [resolvingId, setResolvingId] = useState(null);

  const handleResolveIncident = async (e, incidentId) => {
    e.stopPropagation();
    setResolvingId(incidentId);
    try {
      const res = await fetch(`${API_BASE}/api/v1/incidents/${incidentId}/status`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status: 'resolved' }),
      });
      if (res.ok) {
        onIncidentResolved?.(incidentId);
      }
    } catch (err) {
      console.error('[FleetSideDrawer] Failed to resolve incident:', err);
    } finally {
      setResolvingId(null);
    }
  };

  const hazardFeatures = useMemo(() => hazardData?.features ?? [], [hazardData]);

  const sortedTrips = useMemo(() => {
    if (!fleetData?.active_trips) return [];
    let trips = [...fleetData.active_trips];

    if (tripFilter === 'REROUTED') {
      trips = trips.filter((t) => t.status === 'REROUTED');
    } else if (tripFilter === 'EMERGENCY') {
      trips = trips.filter((t) => t.priority_level === 'EMERGENCY');
    } else if (tripFilter !== 'ALL') {
      trips = trips.filter((t) => t.commodity_type === tripFilter);
    }

    if (search.trim()) {
      const q = search.toLowerCase();
      trips = trips.filter(t =>
        (t.license_plate || '').toLowerCase().includes(q) ||
        (t.organization || '').toLowerCase().includes(q) ||
        (t.vehicle_name || '').toLowerCase().includes(q) ||
        (t.origin_name || '').toLowerCase().includes(q) ||
        (t.dest_name || '').toLowerCase().includes(q)
      );
    }

    return trips.sort((a, b) => {
      // Selected first
      if (a.trip_id === selectedTripId) return -1;
      if (b.trip_id === selectedTripId) return 1;
      // Then by priority
      const pa = PRIORITY_CONFIG[a.priority_level]?.order ?? 3;
      const pb = PRIORITY_CONFIG[b.priority_level]?.order ?? 3;
      return pa - pb;
    });
  }, [fleetData, search, tripFilter, selectedTripId]);

  if (isCollapsed) {
    return (
      <button
        className="fleet-drawer-toggle-float"
        onClick={() => setIsCollapsed(false)}
        id="fleet-drawer-toggle"
      >
        🚛 Fleet ({fleetData?.total_active || 0})
        {fleetData?.rerouted_count > 0 && (
          <span className="fleet-drawer-rerouted-badge">{fleetData.rerouted_count}</span>
        )}
      </button>
    );
  }

  return (
    <aside className="fleet-drawer" id="fleet-side-drawer">
      {/* Top heading */}
      <div className="fleet-drawer-header">
        <div className="fleet-drawer-title">
          Shipment
          {fleetData && (
            <span className="fleet-drawer-count-badge">{fleetData.total_active}</span>
          )}
        </div>
        <button className="panel-toggle" onClick={() => setIsCollapsed(true)} title="Collapse">✕</button>
      </div>

      {/* Search */}
      <div className="fleet-search-wrap">
        <span className="fleet-search-icon">🔍</span>
        <input
          type="text"
          className="fleet-search-input"
          placeholder="Search tracking number..."
          value={search}
          onChange={e => setSearch(e.target.value)}
          id="fleet-search-input"
        />
      </div>

      {/* Add Shipment Button */}
      <button className="fleet-add-btn" id="fleet-add-btn" onClick={() => setIsAddModalOpen(true)}>
        + Add Shipment
      </button>

      {/* Quick Filter Chips */}
      <div
        role="group"
        aria-label="Filter shipments"
        style={{ display: 'flex', flexWrap: 'wrap', gap: '5px', padding: '0 14px 8px' }}
      >
        {[
          { id: 'ALL', label: 'All' },
          { id: 'REROUTED', label: '🔀 Rerouted' },
          { id: 'EMERGENCY', label: '🚨 Emergency' },
          { id: 'MEDICINE', label: '💊 Meds' },
          { id: 'FOOD_GRAINS', label: '🌾 Food' },
          { id: 'FUEL', label: '⛽ Fuel' },
        ].map((chip) => {
          const active = tripFilter === chip.id;
          return (
            <button
              key={chip.id}
              type="button"
              aria-pressed={active}
              onClick={() => setTripFilter(chip.id)}
              style={{
                fontSize: '11px',
                padding: '3px 8px',
                borderRadius: '999px',
                border: active ? '1px solid var(--orange)' : '1px solid var(--border)',
                background: active ? 'var(--orange-subtle)' : 'rgba(255,255,255,0.03)',
                color: active ? 'var(--orange)' : 'var(--text-secondary)',
                fontWeight: active ? 600 : 500,
              }}
            >
              {chip.label}
            </button>
          );
        })}
      </div>

      <AddShipmentModal
        isOpen={isAddModalOpen}
        onClose={() => setIsAddModalOpen(false)}
        onCreated={(created) => {
          onShipmentCreated?.(created);
        }}
      />

      {/* Trip Cards */}
      <div className="fleet-drawer-list">
        {loading && !fleetData && (
          <div className="empty-state">
            <div className="loading-spinner" style={{ width: 24, height: 24 }}></div>
            <span className="empty-state-text">Loading fleet...</span>
          </div>
        )}

        {!loading && sortedTrips.length === 0 && (
          <div className="empty-state">
            <span className="empty-state-icon">🚛</span>
            <span className="empty-state-text">No trips found</span>
          </div>
        )}

        {sortedTrips.map((trip) => {
          const isSelected = trip.trip_id === selectedTripId;
          const isRerouted = trip.status === 'REROUTED';
          const commodityIcon = COMMODITY_ICONS[trip.commodity_type] || '📦';
          
          let badgeLabel = 'On The Way';
          let badgeClass = 'tag-standard';
          
          if (isRerouted) {
             badgeLabel = 'Rerouted';
             badgeClass = 'rerouted';
          } else {
             const isEssential = trip.priority_level === 'EMERGENCY' || trip.priority_level === 'HIGH_PRIORITY';
             let isBlocked = false;
             
             if (isEssential && trip.current_route?.coordinates?.length >= 2) {
               try {
                 const routeFeature = turf.lineString(trip.current_route.coordinates);
                 isBlocked = hazardFeatures.some(f => {
                   if (['CRITICAL', 'HIGH'].includes(f.properties?.risk_level)) {
                     // Check if the route LineString intersects the hazard Polygon
                     return turf.booleanIntersects(routeFeature, f);
                   }
                   return false;
                 });
               } catch (e) {
                 console.error("Error checking route intersection", e);
               }
             }
             
             if (isBlocked) {
               badgeLabel = 'Emergency';
               badgeClass = 'tag-emergency';
             }
          }

          let etaTime = '—';
          let etaDate = '';
          if (trip.estimated_arrival) {
            const d = new Date(trip.estimated_arrival);
            etaTime = d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
            etaDate = d.toLocaleDateString([], { month: 'short', day: 'numeric', year: 'numeric' });
          }

          return (
            <div
              key={trip.trip_id}
              className={`logistics-trip-card ${isSelected ? 'selected' : ''}`}
              onClick={() => onSelectTrip?.(trip.trip_id)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' || event.key === ' ') {
                  event.preventDefault();
                  onSelectTrip?.(trip.trip_id);
                }
              }}
              role="button"
              tabIndex={0}
              aria-pressed={isSelected}
              aria-label={`Select vehicle ${trip.license_plate || trip.vehicle_name}`}
              id={`fleet-trip-${trip.trip_id.slice(0, 8)}`}
            >
              {/* Card Header Row */}
              <div className="logistics-card-header">
                <div className="logistics-card-icon">
                  <span>{commodityIcon}</span>
                </div>
                <div className="logistics-card-id-wrapper" style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column' }}>
                  <div className="logistics-card-id" style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                    {trip.license_plate || trip.vehicle_name}
                  </div>
                  <div className="logistics-card-route-preview" style={{ fontSize: '11px', color: isSelected ? 'rgba(255,255,255,0.85)' : 'var(--text-muted)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', marginTop: '1px' }}>
                    {trip.origin_name?.split(',')[0] || 'Origin'} → {trip.dest_name?.split(',')[0] || 'Destination'}
                  </div>
                </div>
                <span className={`logistics-status-badge ${badgeClass}`}>
                  {badgeLabel}
                </span>
              </div>

              {/* ETA Section */}
              {isSelected && (
                <>
                  <div className="logistics-card-divider"></div>
                  <div className="logistics-eta-row">
                    <span className="logistics-eta-label">Estimated Time</span>
                  </div>
                  <div className="logistics-eta-display">
                    <span className="logistics-eta-time">{etaTime}</span>
                    <span className="logistics-eta-date">{etaDate}</span>
                  </div>

                  {/* Progress bar */}
                  <div className="logistics-progress-row">
                    <div className="logistics-progress-dot origin"></div>
                    <div className="logistics-progress-track">
                      <div className="logistics-progress-truck">🚛</div>
                      <div className="logistics-progress-line"></div>
                    </div>
                    <div className="logistics-progress-dot destination">📍</div>
                  </div>

                  <div className="logistics-route-row">
                    <div className="logistics-route-place">
                      <div className="logistics-place-name">{trip.origin_name || 'Origin'}</div>
                    </div>
                    <div className="logistics-route-place right">
                      <div className="logistics-place-name">{trip.dest_name || 'Destination'}</div>
                    </div>
                  </div>

                  <div className="logistics-org-row">
                    <div className="logistics-org-avatar">🏢</div>
                    <div className="logistics-org-info">
                      <div className="logistics-org-name">{trip.organization || 'MargDarshak Logistics'}</div>
                      <div className="logistics-org-role">Organization</div>
                    </div>
                    <div className="logistics-org-actions">
                      <button
                        type="button"
                        className="logistics-org-btn"
                        title="Copy dispatch details"
                        aria-label="Copy dispatch details"
                        onClick={(e) => {
                          e.stopPropagation();
                          navigator.clipboard?.writeText(
                            `${trip.license_plate || trip.vehicle_name} (${trip.origin_name} -> ${trip.dest_name})`,
                          ).catch(() => {});
                        }}
                      >
                        📞
                      </button>
                      <button
                        type="button"
                        className="logistics-org-btn"
                        title="Dispatch SMS advisory"
                        aria-label="Dispatch SMS advisory"
                        onClick={async (e) => {
                          e.stopPropagation();
                          try {
                            const res = await fetch(`${API_BASE}/api/v1/sms/dispatch-alert`, {
                              method: 'POST',
                              headers: { 'Content-Type': 'application/json' },
                              body: JSON.stringify({
                                trip_id: String(trip.trip_id),
                                status: trip.status,
                                district: trip.dest_name || 'Destination Hub',
                              }),
                            });
                            if (res.ok) {
                              onAlertDispatched?.({
                                phone: trip.license_plate || trip.vehicle_name,
                                message: `SMS advisory sent to ${trip.dest_name} officer for ${trip.origin_name} → ${trip.dest_name}.`,
                              });
                            }
                          } catch {}
                        }}
                      >
                        💬
                      </button>
                    </div>
                  </div>

                  {isRerouted && trip.delay_minutes > 0 && (
                    <div className="logistics-delay-banner">
                      ⚠️ +{trip.delay_minutes} min delay due to route change
                    </div>
                  )}
                </>
              )}
            </div>
          );
        })}
      </div>

      {/* Incident Feed — embedded below */}
      <div className="fleet-incident-section">
        <div className="fleet-incident-section-title">
          ⚠️ Active Incidents
          {incidents.length > 0 && <span className="panel-badge">{incidents.length}</span>}
          <button
            type="button"
            className="fleet-incident-add-btn"
            onClick={() => setShowReportModal(true)}
            title="Report an incident received by radio, phone, or another channel"
          >
            + Report
          </button>
        </div>
        {incidents.length > 0 && (
          <div className="fleet-incident-list">
            {(showAllIncidents ? incidents : incidents.slice(0, 4)).map((inc) => {
              // The satellite-SMS bridge (#74) writes this exact sentinel while
              // the photo is still in flight, so it must be distinguished from
              // an app report that simply has no photo — showing a blank
              // thumbnail for both would read as "no evidence" for a report
              // that is actually still arriving.
              const imagePending = inc.image_url === 'PENDING_NETWORK_SYNC';
              const hasRealImage = inc.image_url && !imagePending;
              return (
                <div
                  key={inc.id}
                  className="fleet-incident-row"
                  onClick={() => onIncidentFlyTo?.(inc.lng, inc.lat)}
                >
                  {hasRealImage ? (
                    <img src={inc.image_url} alt="" className="fleet-incident-thumb" />
                  ) : (
                    <span className="fleet-incident-emoji">{INCIDENT_EMOJI[inc.type] || '⚠️'}</span>
                  )}
                  <div className="fleet-incident-info">
                    <div className="fleet-incident-type" style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                      <span>{(inc.type || '').replace(/_/g, ' ')}</span>
                      <span style={{ fontSize: '0.75em', color: 'var(--text-muted, #888)', fontWeight: 'normal', whiteSpace: 'nowrap' }}>
                        ({inc.lat?.toFixed(4)}, {inc.lng?.toFixed(4)}{inc.area ? ` - ${inc.area}` : ''})
                      </span>
                    </div>
                    <div className="fleet-incident-time">{timeAgo(inc.created_at)}</div>
                  </div>
                  {imagePending && (
                    <span className="fleet-incident-pending-badge" title="Reported via satellite SMS — photo not yet synced">
                      📡 pending
                    </span>
                  )}
                  <button
                    type="button"
                    disabled={resolvingId === inc.id}
                    onClick={(e) => handleResolveIncident(e, inc.id)}
                    title="Mark incident resolved"
                    aria-label={`Resolve ${inc.type} incident`}
                    style={{
                      fontSize: '10px',
                      padding: '2px 6px',
                      borderRadius: '4px',
                      border: '1px solid rgba(34,197,94,0.4)',
                      background: 'rgba(34,197,94,0.1)',
                      color: '#4ade80',
                      marginRight: '4px',
                    }}
                  >
                    {resolvingId === inc.id ? '…' : '✓'}
                  </button>
                  <span className={`fleet-incident-dot ${inc.status}`}></span>
                </div>
              );
            })}
            {incidents.length > 4 && (
              <button
                type="button"
                onClick={() => setShowAllIncidents((v) => !v)}
                style={{
                  width: '100%',
                  marginTop: '6px',
                  padding: '5px 8px',
                  fontSize: '11px',
                  background: 'rgba(255,255,255,0.04)',
                  border: '1px solid rgba(255,255,255,0.1)',
                  borderRadius: '6px',
                  color: '#94a3b8',
                }}
              >
                {showAllIncidents ? 'Show fewer incidents' : `Show all ${incidents.length} incidents`}
              </button>
            )}
          </div>
        )}
      </div>

      {showReportModal && (
        <ReportIncidentModal
          mapCenter={mapCenter}
          onClose={() => setShowReportModal(false)}
        />
      )}
    </aside>
  );
}
