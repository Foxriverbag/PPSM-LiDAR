import 'ol/ol.css';
import './map.css';
import Map from 'ol/Map.js';
import View from 'ol/View.js';
import Graticule from 'ol/layer/Graticule.js';
import ImageLayer from 'ol/layer/Image.js';
import TileLayer from 'ol/layer/Tile.js';
import VectorLayer from 'ol/layer/Vector.js';
import GeoJSON from 'ol/format/GeoJSON.js';
import ImageStatic from 'ol/source/ImageStatic.js';
import OSM from 'ol/source/OSM.js';
import VectorSource from 'ol/source/Vector.js';
import XYZ from 'ol/source/XYZ.js';
import {Attribution, defaults as defaultControls, ScaleLine} from 'ol/control.js';
import {toLonLat} from 'ol/proj.js';
import {Circle as CircleStyle, Fill, Stroke, Style} from 'ol/style.js';

// 地图程序来自本地打包文件；在线底图只有用户主动开启时才请求。
let bridge = null;
let activeBasemap = 'none';
let tiandituLabelsVisible = true;
let basemapErrorReported = false;
const basemapCredentials = {tiandituKey: '', esriToken: ''};

function reportBasemapError(message) {
  basemapStatus.textContent = message;
  basemapStatus.classList.add('error');
  if (!basemapErrorReported && bridge) bridge.basemapError(message);
  basemapErrorReported = true;
}

function watchSource(source, name) {
  source.on('tileloaderror', () => {
    if (activeBasemap === name || (name === 'tianditu-labels' && activeBasemap === 'tianditu')) {
      reportBasemapError(`${basemapNames[activeBasemap]}服务不可用，请检查网络或认证配置。`);
    }
  });
  source.on('tileloadend', () => {
    if (activeBasemap === name || (name === 'tianditu-labels' && activeBasemap === 'tianditu')) {
      basemapStatus.textContent = '';
      basemapStatus.classList.remove('error');
    }
  });
  return source;
}

const osmLayer = new TileLayer({visible: false, zIndex: -100});
const tiandituLayer = new TileLayer({visible: false, zIndex: -100});
const tiandituLabelLayer = new TileLayer({visible: false, zIndex: -99});
const esriLayer = new TileLayer({visible: false, zIndex: -100});
const opentopoLayer = new TileLayer({visible: false, zIndex: -100});
const basemapLayers = {
  osm: osmLayer,
  tianditu: tiandituLayer,
  esri: esriLayer,
  opentopo: opentopoLayer,
};
const map = new Map({
  target: 'map',
  layers: [osmLayer, tiandituLayer, tiandituLabelLayer, esriLayer, opentopoLayer],
  view: new View({center: [0, 0], zoom: 2, projection: 'EPSG:3857'}),
  controls: defaultControls({attribution: false}).extend([
    new Attribution({collapsible: false}),
    new ScaleLine(),
  ]),
});

const graticule = new Graticule({
  showLabels: true,
  strokeStyle: new Stroke({color: 'rgba(75, 105, 118, 0.35)', width: 1}),
});
graticule.setMap(map);

const layers = new globalThis.Map();

const basemapNames = {
  none: '无底图',
  osm: 'OpenStreetMap',
  tianditu: '天地图影像',
  esri: 'Esri World Imagery',
  opentopo: 'OpenTopoMap',
};

const basemapControl = document.createElement('div');
basemapControl.className = 'basemap-control';
basemapControl.innerHTML = `
  <button class="basemap-toggle" type="button" aria-expanded="false">底图</button>
  <div class="basemap-panel" hidden>
    <div class="basemap-title">底图</div>
    ${Object.entries(basemapNames).map(([value, label]) =>
      `<label><input type="radio" name="basemap" value="${value}"> ${label}</label>`).join('')}
    <label class="basemap-label-option"><input type="checkbox" class="tianditu-labels"> 中文地名注记</label>
    <button class="basemap-config" type="button">底图服务配置…</button>
    <div class="basemap-status" aria-live="polite"></div>
  </div>`;
document.getElementById('map').appendChild(basemapControl);
const basemapToggle = basemapControl.querySelector('.basemap-toggle');
const basemapPanel = basemapControl.querySelector('.basemap-panel');
const labelCheckbox = basemapControl.querySelector('.tianditu-labels');
const basemapStatus = basemapControl.querySelector('.basemap-status');

basemapToggle.addEventListener('click', () => {
  const opening = basemapPanel.hidden;
  basemapPanel.hidden = !opening;
  basemapToggle.setAttribute('aria-expanded', String(opening));
});

basemapControl.querySelectorAll('input[name="basemap"]').forEach((radio) => {
  radio.addEventListener('change', () => {
    applyBasemap(radio.value, labelCheckbox.checked, true);
    basemapPanel.hidden = true;
    basemapToggle.setAttribute('aria-expanded', 'false');
  });
});
labelCheckbox.addEventListener('change', () => applyBasemap(activeBasemap, labelCheckbox.checked, true));
basemapControl.querySelector('.basemap-config').addEventListener('click', () => {
  if (bridge) bridge.requestBasemapConfig();
});

function tiandituUrl(layer, key) {
  return `https://t{0-7}.tianditu.gov.cn/${layer}_w/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0&LAYER=${layer}&STYLE=default&TILEMATRIXSET=w&FORMAT=tiles&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}&tk=${encodeURIComponent(key)}`;
}

function configureBasemaps(payload) {
  basemapCredentials.tiandituKey = payload.tiandituKey || '';
  basemapCredentials.esriToken = payload.esriToken || '';
  osmLayer.setSource(watchSource(new OSM({
    url: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
  }), 'osm'));
  opentopoLayer.setSource(watchSource(new XYZ({
    url: 'https://{a-c}.tile.opentopomap.org/{z}/{x}/{y}.png',
    maxZoom: 17,
    attributions: '© OpenStreetMap contributors, SRTM | Map style © OpenTopoMap (CC-BY-SA)',
  }), 'opentopo'));
  tiandituLayer.setSource(basemapCredentials.tiandituKey ? watchSource(new XYZ({
    url: tiandituUrl('img', basemapCredentials.tiandituKey), maxZoom: 18,
    attributions: '© 天地图 | GS(2025)1508号',
  }), 'tianditu') : null);
  tiandituLabelLayer.setSource(basemapCredentials.tiandituKey ? watchSource(new XYZ({
    url: tiandituUrl('cia', basemapCredentials.tiandituKey), maxZoom: 18,
    attributions: '© 天地图 | GS(2025)1508号',
  }), 'tianditu-labels') : null);
  esriLayer.setSource(basemapCredentials.esriToken ? watchSource(new XYZ({
    url: `https://ibasemaps-api.arcgis.com/arcgis/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}?token=${encodeURIComponent(basemapCredentials.esriToken)}`,
    maxZoom: 23,
    attributions: 'Esri, Maxar, Earthstar Geographics, and the GIS User Community',
  }), 'esri') : null);
  applyBasemap(activeBasemap, tiandituLabelsVisible, false);
}

function applyBasemap(type, labels, notify) {
  if (!Object.hasOwn(basemapNames, type)) type = 'none';
  activeBasemap = type;
  tiandituLabelsVisible = Boolean(labels);
  basemapErrorReported = false;
  basemapStatus.textContent = '';
  basemapStatus.classList.remove('error');
  Object.entries(basemapLayers).forEach(([name, layer]) => layer.setVisible(name === type));
  tiandituLabelLayer.setVisible(type === 'tianditu' && tiandituLabelsVisible);
  const selected = basemapControl.querySelector(`input[name="basemap"][value="${type}"]`);
  if (selected) selected.checked = true;
  labelCheckbox.checked = tiandituLabelsVisible;
  labelCheckbox.disabled = type !== 'tianditu';
  if (type === 'tianditu' && !basemapCredentials.tiandituKey) {
    reportBasemapError('天地图影像需要先配置本机 API Key。');
  } else if (type === 'esri' && !basemapCredentials.esriToken) {
    reportBasemapError('Esri World Imagery 需要先配置 Esri API Key 或访问令牌。');
  }
  if (notify && bridge) bridge.basemapChanged(type, tiandituLabelsVisible);
  map.render();
  return type;
}

const colorbar = document.createElement('div');
colorbar.className = 'raster-colorbar';
colorbar.innerHTML = `
  <div class="raster-colorbar-heading"></div>
  <div class="raster-colorbar-body">
    <div class="raster-colorbar-gradient"></div>
    <div class="raster-colorbar-labels">
      <span class="raster-colorbar-max"></span>
      <span class="raster-colorbar-min"></span>
    </div>
  </div>`;
document.getElementById('map').appendChild(colorbar);

function fitLayer(layer) {
  const extent = layer.getSource().getExtent();
  if (extent && extent.every(Number.isFinite)) {
    map.getView().fit(extent, {padding: [40, 40, 40, 40], maxZoom: 15});
  }
}

function vectorStyle(color) {
  return new Style({
    fill: new Fill({color: color + '33'}),
    stroke: new Stroke({color, width: 2}),
    image: new CircleStyle({
      radius: 5,
      fill: new Fill({color}),
      stroke: new Stroke({color: '#ffffff', width: 1}),
    }),
  });
}

window.mapApi = {
  configureBasemaps(payload) {
    configureBasemaps(payload);
    return true;
  },
  setBasemap(payload) {
    return applyBasemap(payload.type, payload.labels, false);
  },
  addVector(payload) {
    const features = new GeoJSON().readFeatures(payload.geojson, {
      dataProjection: 'EPSG:4326',
      featureProjection: 'EPSG:3857',
    });
    const layer = new VectorLayer({
      source: new VectorSource({features}),
      style: vectorStyle(payload.color || '#0c74a6'),
    });
    layers.set(payload.id, layer);
    map.addLayer(layer);
    fitLayer(layer);
    return features.length;
  },
  addRaster(payload) {
    const layer = new ImageLayer({
      source: new ImageStatic({
        url: payload.url,
        imageExtent: payload.extent,
        projection: 'EPSG:3857',
      }),
    });
    layers.set(payload.id, layer);
    map.addLayer(layer);
    fitLayer(layer);
    return true;
  },
  updateRaster(payload) {
    const layer = layers.get(payload.id);
    if (!(layer instanceof ImageLayer)) return false;
    layer.setSource(new ImageStatic({
      url: payload.url,
      imageExtent: payload.extent,
      projection: 'EPSG:3857',
    }));
    return true;
  },
  setColorbar(payload) {
    if (!payload) {
      colorbar.classList.remove('visible');
      return false;
    }
    const title = payload.unit ? `${payload.title} (${payload.unit})` : payload.title;
    colorbar.querySelector('.raster-colorbar-heading').textContent = title;
    colorbar.querySelector('.raster-colorbar-gradient').style.background =
      `linear-gradient(to top, ${payload.colors.join(', ')})`;
    colorbar.querySelector('.raster-colorbar-max').textContent = payload.maximumLabel ?? String(payload.maximum);
    colorbar.querySelector('.raster-colorbar-min').textContent = payload.minimumLabel ?? String(payload.minimum);
    colorbar.classList.add('visible');
    return true;
  },
  remove(id) {
    const layer = layers.get(id);
    if (!layer) return false;
    map.removeLayer(layer);
    layers.delete(id);
    return true;
  },
  setVisible(id, visible) {
    const layer = layers.get(id);
    if (layer) layer.setVisible(visible);
  },
  setOpacity(id, opacity) {
    const layer = layers.get(id);
    if (layer) layer.setOpacity(opacity);
  },
  setColor(id, color) {
    const layer = layers.get(id);
    if (layer instanceof VectorLayer) layer.setStyle(vectorStyle(color));
  },
  setOrder(ids) {
    ids.forEach((id, index) => {
      const layer = layers.get(id);
      if (layer) layer.setZIndex(ids.length - index);
    });
  },
  zoomTo(id) {
    const layer = layers.get(id);
    if (layer) fitLayer(layer);
  },
  layerCount() {
    return layers.size;
  },
  basemapState() {
    return {
      type: activeBasemap,
      labels: tiandituLabelsVisible,
      center: map.getView().getCenter(),
      zoom: map.getView().getZoom(),
      dataLayerCount: layers.size,
      colorbarVisible: colorbar.classList.contains('visible'),
      status: basemapStatus.textContent,
    };
  },
};

map.on('pointermove', (event) => {
  if (!bridge) return;
  const [longitude, latitude] = toLonLat(event.coordinate);
  bridge.coordinateMoved(longitude, latitude);
});

new QWebChannel(qt.webChannelTransport, (channel) => {
  bridge = channel.objects.mapBridge;
  bridge.mapReady();
});
