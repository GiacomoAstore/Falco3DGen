const fs = require('fs');
const path = require('path');

const DEBUG_PORT = 9222;
const TARGET_URL = 'http://localhost:7860';
const REPO_ROOT = path.resolve(__dirname, '..');
const HUMAN_GLB = path.join(REPO_ROOT, 'tests', 'fixtures', 'fixture_canonical_apose.glb');

function delay(ms) {
    return new Promise(resolve => setTimeout(resolve, ms));
}

async function waitFor(client, expression, description, timeoutMs = 30000) {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
        const result = await client.eval(expression);
        if (result) return result;
        await delay(250);
    }
    throw new Error(`Timed out waiting for ${description}`);
}

async function dragMarker(client, boneName, target, dx = 2, dy = 1) {
    const selector = `circle[data-bone="${boneName}"][data-target="${target}"]`;
    const start = await client.eval(`(() => {
        const svg = document.getElementById('skeleton-canvas-overlay');
        const dot = svg.querySelector(${JSON.stringify(selector)});
        const rect = dot?.getBoundingClientRect();
        return dot ? {
            x: rect.left + rect.width / 2,
            y: rect.top + rect.height / 2,
            before: window.getActiveSkeletonGraph()?.bones.find(bone => bone.name === ${JSON.stringify(boneName)})?.[${JSON.stringify(target)}]?.slice()
        } : null;
    })()`);
    if (!start) throw new Error(`Guided marker is missing: ${boneName}:${target}`);
    await client.send('Input.dispatchMouseEvent', {
        type: 'mousePressed', x: start.x, y: start.y, button: 'left', clickCount: 1,
    });
    await client.send('Input.dispatchMouseEvent', {
        type: 'mouseMoved', x: start.x + dx, y: start.y + dy, button: 'left', buttons: 1,
    });
    await client.send('Input.dispatchMouseEvent', {
        type: 'mouseReleased', x: start.x + dx, y: start.y + dy, button: 'left', clickCount: 1,
    });
    const moved = await waitFor(
        client,
        `(() => {
            const point = window.getActiveSkeletonGraph()?.bones.find(bone => bone.name === ${JSON.stringify(boneName)})?.[${JSON.stringify(target)}];
            const before = ${JSON.stringify(start.before)};
            return point && before && Math.hypot(...point.map((value, index) => value - before[index])) > 1e-5;
        })()`,
        `${boneName}:${target} marker edit`
    );
    if (!moved) throw new Error(`Guided marker did not change: ${boneName}:${target}`);
    await waitFor(
        client,
        `window.isGuidedMarkerEditPending?.() === false`,
        `${boneName}:${target} edit completion`
    );
}

class CDPClient {
    constructor(wsUrl) {
        this.ws = new WebSocket(wsUrl);
        this.nextId = 1;
        this.callbacks = new Map();
        this.exceptions = [];
        this.consoleErrors = [];
    }

    async connect() {
        await new Promise((resolve, reject) => {
            this.ws.onopen = resolve;
            this.ws.onerror = reject;
        });
        this.ws.onmessage = event => {
            const message = JSON.parse(event.data);
            if (message.id && this.callbacks.has(message.id)) {
                const { resolve, reject } = this.callbacks.get(message.id);
                this.callbacks.delete(message.id);
                if (message.error) reject(new Error(message.error.message));
                else resolve(message.result);
            } else if (message.method === 'Runtime.exceptionThrown') {
                this.exceptions.push(message.params);
            } else if (message.method === 'Log.entryAdded' && message.params?.entry?.level === 'error') {
                this.consoleErrors.push(message.params.entry);
            }
        };
        await this.send('Runtime.enable');
        await this.send('Log.enable');
        await this.send('Page.enable');
    }

    send(method, params = {}) {
        return new Promise((resolve, reject) => {
            const id = this.nextId++;
            this.callbacks.set(id, { resolve, reject });
            this.ws.send(JSON.stringify({ id, method, params }));
        });
    }

    async eval(expression) {
        const result = await this.send('Runtime.evaluate', {
            expression,
            returnByValue: true,
            awaitPromise: true,
        });
        if (result.exceptionDetails) {
            throw new Error(`Browser evaluation failed: ${JSON.stringify(result.exceptionDetails)}`);
        }
        return result.result?.value;
    }

    async uploadFile(selector, filePath) {
        const document = await this.send('DOM.getDocument', { depth: -1 });
        const node = await this.send('DOM.querySelector', {
            nodeId: document.root.nodeId,
            selector,
        });
        if (!node.nodeId) throw new Error(`File input not found: ${selector}`);
        await this.send('DOM.setFileInputFiles', { nodeId: node.nodeId, files: [filePath] });
    }

    close() {
        this.ws.close();
    }
}

async function main() {
    if (!fs.existsSync(HUMAN_GLB)) throw new Error(`Missing humanoid fixture: ${HUMAN_GLB}`);
    const targetsResponse = await fetch(`http://127.0.0.1:${DEBUG_PORT}/json`);
    if (!targetsResponse.ok) throw new Error(`Chrome remote debugging unavailable on port ${DEBUG_PORT}`);
    const targets = await targetsResponse.json();
    const page = targets.find(target => target.type === 'page' && target.webSocketDebuggerUrl);
    if (!page) throw new Error('No Chrome page is available on the configured debugging port');

    const client = new CDPClient(page.webSocketDebuggerUrl);
    try {
        await client.connect();
        await client.send('Emulation.setDeviceMetricsOverride', {
            width: 1920, height: 900, deviceScaleFactor: 1, mobile: false,
        });
        await client.send('Page.navigate', { url: TARGET_URL });
        await waitFor(client, `document.getElementById('mode-tab-skeleton-studio')`, 'Falco3DGen Web UI');
        const serverStatus = await waitFor(
            client,
            `(() => {
                const text = document.getElementById('server-status-pill')?.textContent || '';
                return /AI Ready|AI Pronto/i.test(text) && /Blender Ready|Blender Pronto/i.test(text)
                    ? text.trim() : null;
            })()`,
            'AI and Blender readiness'
        );
        console.log(`UI server status: ${serverStatus}`);
        client.exceptions.length = 0;
        client.consoleErrors.length = 0;
        await client.eval(`document.getElementById('mode-tab-skeleton-studio').click()`);
        await client.uploadFile('#studio-upload-glb-input', HUMAN_GLB);

        const ready = await waitFor(
            client,
            `(() => {
                const badge = document.getElementById('skel-validation-badge')?.textContent || '';
                const button = document.getElementById('guided-markers-btn');
                return badge.includes('21 ossa') && button && !button.disabled;
            })()`,
            'complete humanoid skeleton with editable toes and guided markers'
        );
        if (!ready) throw new Error('Humanoid proposal did not enable guided markers');
        await client.eval(`document.getElementById('cam-view-front').click()`);
        await delay(250);

        const transformResult = await client.eval(`(() => {
            const graph = {
                coordinate_space: 'blender_z_up',
                bones: [{
                    name: 'LeftHand',
                    parent: 'LeftForeArm',
                    side: 'left',
                    id: 'bone_lefthand',
                    head: [1, 2, 3],
                    tail: [4, 5, 6]
                }]
            };
            window.applyTransformMetaToSkeletonGraph(graph, {
                facing_flipped_180: true,
                mesh_matrix: [
                    [0, -1, 0, 10],
                    [1, 0, 0, 20],
                    [0, 0, 2, 30],
                    [0, 0, 0, 1]
                ]
            });
            return graph;
        })()`);
        const transformedBone = transformResult.bones[0];
        if (JSON.stringify(transformedBone.head) !== JSON.stringify([8, 21, 36])
            || JSON.stringify(transformedBone.tail) !== JSON.stringify([5, 24, 42])
            || transformedBone.name !== 'LeftHand'
            || transformedBone.parent !== 'LeftForeArm'
            || transformedBone.side !== 'left'
            || transformedBone.id !== 'bone_lefthand'
            || transformResult.coordinate_space !== 'blender_normalized') {
            throw new Error(`Mesh transform changed joint coordinates or anatomical sides incorrectly: ${JSON.stringify(transformResult)}`);
        }

        await client.eval(`document.getElementById('guided-markers-btn').click()`);
        const markerState = await waitFor(
            client,
            `(() => {
                const svg = document.getElementById('skeleton-canvas-overlay');
                const markers = [...(svg?.querySelectorAll('circle[data-marker]') || [])];
                const groups = new Set(markers.map(marker => marker.dataset.marker));
                return document.getElementById('guided-markers-help')?.style.display === 'inline'
                    ? { count: markers.length, groups: [...groups], labels: svg.querySelectorAll('.skel-marker-label').length }
                    : null;
            })()`,
            'fourteen interactive markers in eight anatomical groups'
        );
        if (markerState.count !== 14 || markerState.groups.length !== 8 || markerState.labels !== 14) {
            throw new Error(`Unexpected marker overlay: ${JSON.stringify(markerState)}`);
        }
        const footMarkerState = await client.eval(`(() => {
            const svg = document.getElementById('skeleton-canvas-overlay');
            const markers = [...(svg?.querySelectorAll('circle[data-marker]') || [])];
            return {
                ankle: markers.some(marker => marker.dataset.bone === 'LeftFoot' && marker.dataset.target === 'head'),
                forefoot: markers.some(marker => marker.dataset.bone === 'LeftFoot' && marker.dataset.target === 'tail'),
                toeTip: markers.some(marker => marker.dataset.bone === 'LeftToes' && marker.dataset.target === 'tail')
            };
        })()`);
        if (!footMarkerState.ankle || !footMarkerState.forefoot || !footMarkerState.toeTip) {
            throw new Error(`Foot and toe endpoint markers are missing: ${JSON.stringify(footMarkerState)}`);
        }
        const blockedMarkers = await client.eval(`(() => [...document.querySelectorAll('circle[data-marker]')]
            .map(marker => {
                const rect = marker.getBoundingClientRect();
                const hit = document.elementFromPoint(
                    rect.left + rect.width / 2,
                    rect.top + rect.height / 2
                );
                return hit === marker ? null : {
                    bone: marker.dataset.bone,
                    target: marker.dataset.target,
                    viewport: [innerWidth, innerHeight],
                    rect: [rect.left, rect.top, rect.width, rect.height],
                    hit: hit ? {
                        tag: hit.tagName,
                        id: hit.id,
                        className: typeof hit.className === 'string' ? hit.className : hit.className?.baseVal,
                        bone: hit.dataset?.bone,
                        marker: hit.dataset?.marker
                    } : null
                };
            })
            .filter(Boolean))()`); 
        if (blockedMarkers.length) {
            throw new Error(`Guided markers are occluded by other UI elements: ${JSON.stringify(blockedMarkers)}`);
        }
        if (process.env.GUIDED_MARKERS_SCREENSHOT) {
            const screenshot = await client.send('Page.captureScreenshot', { format: 'png' });
            const screenshotPath = path.resolve(process.env.GUIDED_MARKERS_SCREENSHOT);
            fs.mkdirSync(path.dirname(screenshotPath), { recursive: true });
            fs.writeFileSync(screenshotPath, Buffer.from(screenshot.data, 'base64'));
            console.log(`Marker overlay screenshot: ${screenshotPath}`);
        }
        await client.eval(`(() => {
            window.__guidedEditRequests = [];
            const symmetry = document.getElementById('skel-symmetry-check');
            if (!symmetry || symmetry.checked) throw new Error('L/R mirroring must be available and disabled by default');
            const nativeFetch = window.fetch.bind(window);
            window.fetch = (input, init) => {
                if (input === '/api/skeleton/edit') {
                    try { window.__guidedEditRequests.push(JSON.parse(init.body)); } catch {}
                }
                return nativeFetch(input, init);
            };
            const graph = window.getActiveSkeletonGraph();
            window.__guidedMarkerBefore = graph.bones.find(bone => bone.name === 'LeftHand').head.slice();
            window.__guidedMarkerRightBefore = graph.bones.find(bone => bone.name === 'RightHand').head.slice();
        })()`);

        const start = await client.eval(`(() => {
            const svg = document.getElementById('skeleton-canvas-overlay');
            const dot = svg.querySelector('circle[data-bone="LeftHand"][data-target="head"]');
            const rect = dot?.getBoundingClientRect();
            return dot ? {
                x: rect.left + rect.width / 2,
                y: rect.top + rect.height / 2
            } : null;
        })()`);
        if (!start) throw new Error('Left wrist marker is missing');
        await client.send('Input.dispatchMouseEvent', {
            type: 'mousePressed', x: start.x, y: start.y, button: 'left', clickCount: 1,
        });
        await client.send('Input.dispatchMouseEvent', {
            type: 'mouseMoved', x: start.x + 5, y: start.y, button: 'left', buttons: 1,
        });
        await client.send('Input.dispatchMouseEvent', {
            type: 'mouseReleased', x: start.x + 5, y: start.y, button: 'left', clickCount: 1,
        });

        const moved = await waitFor(
            client,
            `(() => {
                const graph = window.getActiveSkeletonGraph?.();
                if (!graph || graph.joints_origin !== 'auto+corretto') return null;
                const left = graph.bones.find(bone => bone.name === 'LeftHand')?.head;
                const right = graph.bones.find(bone => bone.name === 'RightHand')?.head;
                return left && right ? {
                    left, right,
                    changed: Math.hypot(...left.map((value, index) => value - window.__guidedMarkerBefore[index])) > 1e-4,
                    rightUnchanged: Math.hypot(...right.map((value, index) => value - window.__guidedMarkerRightBefore[index])) < 1e-5
                } : null;
            })()`,
            'clamped marker edit without mirroring the opposite wrist'
        );
        if (!moved.changed) throw new Error(`Wrist marker did not move: ${JSON.stringify(moved)}`);
        if (!moved.rightUnchanged) throw new Error(`Moving the left wrist also changed the right wrist: ${JSON.stringify(moved)}`);
        const clampRequest = await client.eval(`window.__guidedEditRequests.some(request =>
            request.action === 'move_joint'
            && request.params?.bone_name === 'LeftHand'
            && request.params?.clamp_to_mesh === true
            && !Object.prototype.hasOwnProperty.call(request.params || {}, 'symmetry')
        )`);
        if (!clampRequest) throw new Error('Guided marker drag did not request SDF clamping without symmetry');

        await client.eval(`document.getElementById('skel-undo-btn').click()`);
        const undone = await waitFor(
            client,
            `(() => {
                const head = window.getActiveSkeletonGraph()?.bones.find(bone => bone.name === 'LeftHand')?.head;
                return head && Math.hypot(...head.map((value, index) => value - window.__guidedMarkerBefore[index])) < 1e-5;
            })()`,
            'marker edit undo'
        );
        if (!undone) throw new Error('Undo did not restore the marker position');
        await client.eval(`document.getElementById('skel-redo-btn').click()`);
        await waitFor(
            client,
            `(() => {
                const head = window.getActiveSkeletonGraph()?.bones.find(bone => bone.name === 'LeftHand')?.head;
                return head && Math.hypot(...head.map((value, index) => value - window.__guidedMarkerBefore[index])) > 1e-4;
            })()`,
            'marker edit redo'
        );
        await waitFor(client, `window.isGuidedMarkerEditPending?.() === false`, 'redo request completion');

        const mirrorBaseline = await client.eval(`(() => {
            const graph = window.getActiveSkeletonGraph();
            return {
                left: graph.bones.find(bone => bone.name === 'LeftHand')?.head?.slice(),
                right: graph.bones.find(bone => bone.name === 'RightHand')?.head?.slice()
            };
        })()`);
        await client.eval(`document.getElementById('skel-symmetry-check').checked = true`);
        await dragMarker(client, 'LeftHand', 'head', 6, 1);
        const mirrored = await waitFor(
            client,
            `(() => {
                const right = window.getActiveSkeletonGraph()?.bones.find(bone => bone.name === 'RightHand')?.head;
                return right && Math.hypot(...right.map((value, index) => value - ${JSON.stringify(mirrorBaseline.right)}[index])) > 1e-5;
            })()`,
            'explicit L/R marker mirroring'
        );
        if (!mirrored) throw new Error('Enabling the symmetry control did not mirror the opposite wrist');
        const mirrorRequest = await client.eval(`window.__guidedEditRequests.some(request =>
            request.action === 'move_joint'
            && request.params?.bone_name === 'LeftHand'
            && request.params?.symmetry === true
        )`);
        if (!mirrorRequest) throw new Error('Mirrored marker edit did not send symmetry=true');
        await client.eval(`document.getElementById('skel-symmetry-check').checked = false; document.getElementById('skel-undo-btn').click()`);
        await waitFor(
            client,
            `(() => {
                const graph = window.getActiveSkeletonGraph();
                const left = graph.bones.find(bone => bone.name === 'LeftHand')?.head;
                const right = graph.bones.find(bone => bone.name === 'RightHand')?.head;
                return left && right
                    && Math.hypot(...left.map((value, index) => value - ${JSON.stringify(mirrorBaseline.left)}[index])) < 1e-5
                    && Math.hypot(...right.map((value, index) => value - ${JSON.stringify(mirrorBaseline.right)}[index])) < 1e-5;
            })()`,
            'undo of mirrored marker edit'
        );

        await dragMarker(client, 'LeftLowerArm', 'head');
        await dragMarker(client, 'LeftFoot', 'tail');
        await dragMarker(client, 'LeftToes', 'tail');

        await client.eval(`document.getElementById('guided-markers-btn').click()`);
        const confirmed = await waitFor(
            client,
            `document.getElementById('guided-markers-help')?.style.display === 'none'
                && document.getElementById('guided-markers-btn')?.textContent === 'Marker guidati'
                && window.getActiveSkeletonValidation?.()?.volume_valid === true`,
            'marker confirmation'
        );
        if (!confirmed) throw new Error('Marker confirmation did not exit guided mode');
        const overrideHidden = await client.eval(`document.getElementById('volume-override-control')?.style.display === 'none'
            && document.getElementById('allow-out-of-volume-export-check')?.checked === false`);
        if (!overrideHidden) throw new Error('Volume override should stay hidden when the skeleton is valid');
        const exportGate = await client.eval(`(async () => {
            const graph = window.getActiveSkeletonGraph();
            const before = JSON.stringify(graph);
            const invalidGraph = JSON.parse(before);
            invalidGraph.bones.find(bone => bone.name === 'LeftToes').tail = [100, 100, 100];
            const response = await fetch('/api/rig_animate_export', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    glb_path: window.getActiveSkeletonGlbPath(),
                    rig_type: 'humanoid',
                    animation: 'none',
                    include_toes: true,
                    joints_graph: invalidGraph,
                    template_type: 'humanoid'
                })
            });
            const body = await response.json();
            return {
                status: response.status,
                volume_valid: body.validation?.volume_valid,
                error: body.error || '',
                graphUnchanged: JSON.stringify(window.getActiveSkeletonGraph()) === before
            };
        })()`);
        if (exportGate.status !== 409 || exportGate.volume_valid !== false || !exportGate.graphUnchanged) {
            throw new Error(`Out-of-volume rig was not safely blocked: ${JSON.stringify(exportGate)}`);
        }
        const animatedOverrideGate = await client.eval(`(async () => {
            const graph = JSON.parse(JSON.stringify(window.getActiveSkeletonGraph()));
            graph.bones.find(bone => bone.name === 'LeftToes').tail = [100, 100, 100];
            const response = await fetch('/api/rig_animate_export', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    glb_path: window.getActiveSkeletonGlbPath(),
                    rig_type: 'humanoid',
                    animation: 'all_standard',
                    include_toes: true,
                    joints_graph: graph,
                    template_type: 'humanoid',
                    allow_outside_volume_override: true
                })
            });
            const body = await response.json();
            return { status: response.status, error: body.error || '' };
        })()`);
        if (animatedOverrideGate.status !== 409 || !/posa base/i.test(animatedOverrideGate.error)) {
            throw new Error(`Out-of-volume animation was not blocked by the explicit override: ${JSON.stringify(animatedOverrideGate)}`);
        }
        const unexpectedConsoleErrors = client.consoleErrors.filter(entry =>
            !(entry.url?.endsWith('/api/rig_animate_export') && /409/.test(entry.text || ''))
        );
        if (client.exceptions.length || unexpectedConsoleErrors.length) {
            throw new Error(`Browser errors: ${JSON.stringify({
                exceptions: client.exceptions,
                consoleErrors: unexpectedConsoleErrors,
            })}`);
        }
        console.log('PASS: Chrome UI verified mesh-matrix coordinates, optional L/R mirroring, marker edits with undo/redo, and the base-pose-only volume override gate.');
    } finally {
        await client.send('Emulation.clearDeviceMetricsOverride');
        client.close();
    }
}

main().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
