/**
 * NodeMap Component - Level-4 Operational Dashboard
 * 
 * Global map view showing ONLY watchlist nodes.
 * Node color = decision posture.
 * 
 * Uses Leaflet + OpenStreetMap (free, no token required).
 * NO heatmaps over empty regions.
 * NO implied global coverage.
 */

import React, { useEffect, useState } from 'react';
import { MapContainer, TileLayer, Marker, Popup, useMap } from 'react-leaflet';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';

// Fix for default marker icons in Leaflet with React
import icon from 'leaflet/dist/images/marker-icon.png';
import iconShadow from 'leaflet/dist/images/marker-shadow.png';
import iconRetina from 'leaflet/dist/images/marker-icon-2x.png';

const DefaultIcon = L.icon({
  iconUrl: icon,
  iconRetinaUrl: iconRetina,
  shadowUrl: iconShadow,
  iconSize: [25, 41],
  iconAnchor: [12, 41],
  popupAnchor: [1, -34],
  tooltipAnchor: [16, -28],
  shadowSize: [41, 41]
});

L.Marker.prototype.options.icon = DefaultIcon;

const POSTURE_COLORS = {
  NORMAL: '#4CAF50',    // Green
  WATCH: '#FFC107',     // Amber
  WARNING: '#FF9800',   // Orange
  CRITICAL: '#F44336'   // Red
};

const POSTURE_LABELS = {
  NORMAL: 'Normal Conditions',
  WATCH: 'Elevated Conditions',
  WARNING: 'Significant Risk Conditions',
  CRITICAL: 'Severe Risk Conditions'
};

// Custom marker component for nodes
function NodeMarker({ node, isSelected, onNodeClick }) {
  const color = POSTURE_COLORS[node.posture] || '#9E9E9E';
  
  const markerIcon = L.divIcon({
    className: 'node-marker',
    html: `<div style="
      width: ${isSelected ? '20px' : '12px'};
      height: ${isSelected ? '20px' : '12px'};
      border-radius: 50%;
      background-color: ${color};
      border: ${isSelected ? '3px solid #2196F3' : '2px solid white'};
      box-shadow: 0 2px 4px rgba(0,0,0,0.3);
      cursor: pointer;
    "></div>`,
    iconSize: [isSelected ? 20 : 12, isSelected ? 20 : 12],
    iconAnchor: [isSelected ? 10 : 6, isSelected ? 10 : 6]
  });

  return (
    <Marker
      position={[node.lat, node.lon]}
      icon={markerIcon}
      eventHandlers={{
        click: () => onNodeClick(node)
      }}
    >
      <Popup>
        <div>
          <strong>{node.node_name}</strong><br />
          <span style={{ fontWeight: 'bold', color: color }}>Posture: {node.posture}</span><br />
          OCI: {node.oci?.toFixed(3) || 'N/A'}
          {node.load_index !== undefined && (
            <>
              <br />Load: {node.load_index.toFixed(2)}x
            </>
          )}
          {node.flow_index !== undefined && (
            <>
              <br />Flow: {node.flow_index.toFixed(2)}
            </>
          )}
        </div>
      </Popup>
    </Marker>
  );
}

// Component to center map on nodes
function MapCenter({ nodes }) {
  const map = useMap();
  
  useEffect(() => {
    if (nodes && nodes.length > 0) {
      // Calculate bounds for all nodes (handles global distribution)
      const bounds = L.latLngBounds(
        nodes.map(node => [node.lat, node.lon])
      );
      
      // Check if bounds span across the dateline (180/-180)
      const lons = nodes.map(node => node.lon);
      const minLon = Math.min(...lons);
      const maxLon = Math.max(...lons);
      const spansDateline = (maxLon - minLon) > 180;
      
      if (spansDateline) {
        // For nodes spanning dateline, use world view
        map.setView([20, 0], 2);
      } else {
        // Normal bounds fitting
        map.fitBounds(bounds, { 
          padding: [50, 50],
          maxZoom: 10  // Don't zoom in too much for global nodes
        });
      }
    } else {
      // Default center: World view (for global nodes)
      map.setView([20, 0], 2);
    }
  }, [nodes, map]);
  
  return null;
}

export default function NodeMap({ nodes, onNodeClick, selectedNodeId }) {
  // Default center: World view (for global nodes including new operational nodes)
  const defaultCenter = [20, 0];
  const defaultZoom = 2;

  // Debug logging
  useEffect(() => {
    console.log(`[NodeMap] Received ${nodes?.length || 0} nodes`);
    if (nodes && nodes.length > 0) {
      const validNodes = nodes.filter(node => node && node.lat != null && node.lon != null && node.node_id);
      console.log(`[NodeMap] Valid nodes: ${validNodes.length}`);
      if (validNodes.length < nodes.length) {
        console.warn(`[NodeMap] Filtered out ${nodes.length - validNodes.length} invalid nodes`);
      }
    }
  }, [nodes]);

  if (!nodes || nodes.length === 0) {
    return (
      <div className="node-map-container">
        <div className="map-empty">
          <p>No nodes to display</p>
        </div>
      </div>
    );
  }

  return (
    <div className="node-map-container">
      <MapContainer
        center={defaultCenter}
        zoom={defaultZoom}
        style={{ height: '100%', width: '100%' }}
        scrollWheelZoom={true}
        worldCopyJump={true}
        maxBounds={[[-90, -180], [90, 180]]}
      >
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
          noWrap={false}
        />
        <MapCenter nodes={nodes} />
        {nodes
          .filter(node => {
            const valid = node && node.lat != null && node.lon != null && node.node_id;
            if (!valid && node) {
              console.warn(`[NodeMap] Filtered invalid node:`, node);
            }
            return valid;
          })
          .map(node => (
            <NodeMarker
              key={node.node_id}
              node={node}
              isSelected={node.node_id === selectedNodeId}
              onNodeClick={onNodeClick}
            />
          ))}
      </MapContainer>
    </div>
  );
}
