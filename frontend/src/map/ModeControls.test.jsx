import {describe,it,expect} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import {ModeControls} from './ModeControls.jsx';
import {MapLayerPanel} from './MapPanels.jsx';
import {LAB_DEFAULTS} from './modes.js';
import {FALLBACK_THEMES,EMPTY} from './catalog.js';
describe('Distinct mode interfaces',()=>{
 const props={lab:LAB_DEFAULTS,themes:FALLBACK_THEMES,layer:0,clusters:false,catalog:{geography:{status:'unavailable'}}};
 it('shows actual missing prerequisites for observations and predictions',()=>{const real=renderToStaticMarkup(<ModeControls {...props} mode="observed"/>),predicted=renderToStaticMarkup(<ModeControls {...props} mode="predicted"/>);expect(real).toContain('Sentinel-2 does not supply Landsat thermal');expect(predicted).toContain('validation metrics are required');expect(real).not.toContain('Scenario parameters');expect(predicted).not.toContain('Scenario parameters')});
 it('gives the lab parameter controls and reproducible seed',()=>{const html=renderToStaticMarkup(<ModeControls {...props} mode="demo"/>);for(const text of ['Vegetation deficit','Heat sources','Reset simulation','seed 42','not a city boundary'])expect(html).toContain(text)});
 it('keeps explorer controls geographic',()=>{const html=renderToStaticMarkup(<MapLayerPanel themes={FALLBACK_THEMES} layer={0} year={2025} mode="context" catalog={{}} context={EMPTY} visibility={{}} layerSettings={{}} contextOpacity={{}} query="" results={[]}/>);expect(html).toContain('GEOGRAPHIC CONTEXT');expect(html).not.toContain('ENVIRONMENTAL PRODUCTS');expect(html).not.toContain('Surface temperature')});
});
