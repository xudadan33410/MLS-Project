"""Build the two local PDFs from the final evaluation. Requires reportlab and Pillow."""
import json
from pathlib import Path
from statistics import mean
from xml.sax.saxutils import escape

from PIL import Image
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph, Table, TableStyle

ROOT = Path(__file__).resolve().parents[1]
E = ROOT / "evidence"
D = json.loads((E/"dashboard.json").read_text())["cases"]
R = json.loads((E/"reliability.json").read_text())
base = D["random-42"]
headline_config = base["config"]
privacy_caption = (
    f"Secure aggregation {'on' if headline_config['secure'] else 'off'}. "
    f"Differential privacy {'on' if headline_config['dp'] else 'off'}."
)
W,H = A4
margin = 44
c = Canvas(str(ROOT/"FinalReport.pdf"), pagesize=A4)
c.setTitle("Where's My Money? | Federated edge intelligence")
pageno = 0


def text_at(x, y, text, size=10, color=colors.black, font="Helvetica"):
    c.setFillColor(color)
    c.setFont(font, size)
    c.drawString(x, y, text)


def start(section, title, subtitle):
    global pageno, y
    pageno += 1
    text_at(margin, H-43, "Pocket Journal  /  Federated edge intelligence", 10)
    text_at(margin, H-84, section, 12, font="Helvetica-Bold")
    text_at(margin, H-119, title, 26, font="Times-Bold")
    y = H-136
    para(subtitle, 12.5, 17)
    text_at(margin, 29, "Pocket Journal  /  Technical report", 9)
    c.setFont("Helvetica", 9)
    c.drawRightString(W-margin, 29, f"{pageno} / 8")


def para(t, size=11.5, leading=16):
    global y
    q = Paragraph(t, ParagraphStyle("body", fontName="Times-Roman", fontSize=size,
                                    leading=leading, textColor=colors.black))
    _, height = q.wrap(W-2*margin, 999)
    y -= height
    q.drawOn(c, margin, y)
    y -= 10


def head(t):
    global y
    y -= 13
    text_at(margin, y, t, 14, font="Helvetica-Bold")
    y -= 8


def table(headers, rows, widths=None):
    global y
    widths = widths or [(W-2*margin)/len(headers)] * len(headers)
    def cell(value, header):
        style = ParagraphStyle("cell", fontName="Helvetica-Bold" if header else "Helvetica",
                               fontSize=10, leading=14, textColor=colors.black)
        return Paragraph(escape(str(value)), style)
    data = [[cell(v, i == 0) for v in row] for i, row in enumerate([headers, *rows])]
    t = Table(data, colWidths=widths)
    t.setStyle(TableStyle([
        ("LINEABOVE", (0,0), (-1,0), .7, colors.black),
        ("LINEBELOW", (0,0), (-1,0), .4, colors.black),
        ("LINEBELOW", (0,-1), (-1,-1), .7, colors.black),
        ("VALIGN", (0,0), (-1,-1), "TOP"),
        ("TOPPADDING", (0,0), (-1,-1), 6),
        ("BOTTOMPADDING", (0,0), (-1,-1), 6),
    ]))
    _, height = t.wrap(W-2*margin, 999)
    y -= height
    t.drawOn(c, margin, y)
    y -= 14


def end(source):
    if y < 63:
        raise RuntimeError(f"Report p{pageno}: content overflow ({y})")
    text_at(margin, 54, source, 8)
    c.showPage()


def architecture_figure():
    """Native vector artwork. The different arrow directions also work in grayscale."""
    global y
    height = 210
    c.saveState()
    c.translate(margin, y - height)
    journal = colors.HexColor("#E6F1EC")
    training = colors.HexColor("#EAF1F7")
    stroke = colors.HexColor("#536C74")

    def node(x, bottom, width, title, detail, fill):
        c.setLineWidth(.7)
        c.setStrokeColor(stroke)
        c.setFillColor(fill)
        c.roundRect(x, bottom, width, 40, 5, fill=1, stroke=1)
        c.setFillColor(colors.black)
        c.setFont("Helvetica-Bold", 10.5)
        c.drawCentredString(x + width/2, bottom + 24, title)
        c.setFont("Helvetica", 9.5)
        c.drawCentredString(x + width/2, bottom + 9, detail)

    def arrow(points):
        c.setStrokeColor(stroke)
        c.setFillColor(stroke)
        c.setLineWidth(1.2)
        line = c.beginPath()
        line.moveTo(*points[0])
        for x, yy in points[1:]:
            line.lineTo(x, yy)
        c.drawPath(line)
        x0, y0 = points[-2]
        x1, y1 = points[-1]
        length = ((x1-x0)**2 + (y1-y0)**2)**.5
        dx, dy = (x1-x0)/length, (y1-y0)/length
        tip = c.beginPath()
        tip.moveTo(x1, y1)
        tip.lineTo(x1-6*dx+3*dy, y1-6*dy-3*dx)
        tip.lineTo(x1-6*dx-3*dy, y1-6*dy+3*dx)
        tip.close()
        c.drawPath(tip, stroke=0, fill=1)

    text_at(0, 198, "On-device journal", 11, font="Helvetica-Bold")
    node(0, 145, 125, "Local ledger", "Save confirmed receipt", journal)
    node(181, 145, 142, "User review", "Confirm or edit category", journal)
    node(375, 145, 132, "Receipt classifier", "Read local receipt text", journal)
    arrow([(375, 165), (323, 165)])
    arrow([(181, 165), (125, 165)])

    text_at(0, 113, "Simulated federated training", 11, font="Helvetica-Bold")
    node(0, 35, 125, "Edge clients", "Train on synthetic receipts", training)
    node(181, 60, 142, "Collector A", "Sum first shares", training)
    node(181, 5, 142, "Collector B", "Sum second shares", training)
    node(375, 35, 132, "Coordinator", "Combine cohort sums", training)
    for row_y in (80, 25):
        arrow([(125,55), (148,55), (148,row_y), (181,row_y)])
        arrow([(323,row_y), (349,row_y), (349,55), (375,55)])
    arrow([(441,75), (441,145)])
    c.setFillColor(colors.black)
    c.setFont("Helvetica", 9.5)
    c.drawRightString(432, 112, "Export FP32 or INT8")
    c.restoreState()
    y -= height
    para("Figure 1. The shared model reaches the journal as an inference graph. "
         "Personal receipts stay in the local ledger.", 10.5, 14)


def trace(case):
    return [json.loads(x) for x in (E/"runs"/case/"rounds.jsonl").read_text().splitlines()]


start("01   Executive summary","Where's My Money?","A bilingual receipt classifier trained across simulated phones, tablets and PCs.")
para("A receipt such as “JadeBowl lunch” helps its owner remember a meal, but the merchant and purpose can also reveal personal habits. A journal can suggest expense categories locally. The engineering question is whether devices with different spending patterns can learn a useful shared classifier while keeping individual records on the device.")
head("What the prototype delivers")
para("The Streamlit journal runs inference on a CPU, asks the user to confirm or correct a suggestion, and saves the result to a local SQLite ledger. A separate experiment generates synthetic bilingual purchases on simulated devices. It trains a global model, optionally applies example-level differential privacy and securely aggregates updates through two collectors. The resulting classifier can be selected in the journal.")
table(["Outcome","Evidence from the 24-device experiment"],[
["Generalization","On held-out merchants, global macro-F1 reached 0.743 versus 0.178 for independent device models."],
["Deployable footprint","An INT8 inference graph occupies about 23 KB. A device can switch precision when its resource profile changes."],
["Operational boundary","Rounds below quorum preserve the previous model. A private round of uncertain accounting blocks restart."]],[148,W-2*margin-148])
head("Who benefits and what remains open")
para("The immediate beneficiary is someone who records purchases across languages or encounters a new merchant. The measured outcome is a better category suggestion on synthetic purchases. A reduction in time spent correcting entries, battery savings and user adoption still require a field study. The experiment runs entirely on one host with simulated edge conditions.")
end("Evidence: results/runs/random-42/summary.json, models/, results/reliability.json")

start("02   System architecture","From a purchase to a shared model","The journal and the training simulator have separate data paths.")
architecture_figure()
head("One training round")
para("The coordinator selects eligible devices and distributes the current model. Each device trains on its own synthetic purchases. In secure mode, it splits its sample-weighted update between the two collectors. When enough devices finish both uploads, the coordinator combines the cohort sums to update the global model. The validation split tracks progress after each round.")
head("Workload and partitioning")
para("The generator creates ten expense categories with English and Chinese aliases. The seed-42 split contains 4,992 training, 468 validation, 468 ordinary test and 1,560 unseen-merchant records. Merchant aliases for the final merchant in each category are reserved in both languages. The ordinary test reserves templates from known merchants. Training includes examples with the purpose but no merchant.")
para("Non-IID assignment draws category-specific Dirichlet proportions (concentration 0.45); seed 42 gives 69 to 534 training examples per device at the 24-client scale. The architecture uses a 256-dimensional hashed representation, a 48-unit hidden layer, ReLU and ten outputs. The same feature version and label order must accompany each graph.")
end("Implementation: src/mls/data/transactions.py, src/mls/models/classifier.py, app/lab.py")

start("03   Implementation","Coordinating unequal devices","Two advanced features connect changing device conditions to visible runtime behavior.")
head("Local training and aggregation")
para("FedAvg [1] weights each local model by its training sample count. The FedProx option [2] adds a proximal term with coefficient 0.05 to discourage drift from the round's initial weights. SGD uses learning rate 0.25, momentum 0.8 and minibatches of 16. Clients normally complete one local epoch. Each successful round updates the global model; the last validation result and held-out tests answer different questions.")
table(["Simulated resource","Phone","Tablet","PC"],[
["Nominal examples/s","45","100","260"],["Available memory base (MiB)","36","80","200"],
["Nominal bandwidth (Mbit/s)","3","10","45"],["Online probability","0.86","0.94","0.99"]],[213,94,94,W-2*margin-401])
head("Advanced feature 1  /  Adaptive scheduling")
para("A seeded fleet varies speed, memory, bandwidth and battery within each tier. Round traces add bandwidth jitter, periodic congestion and class-dependent dropout. Clients with less than 32 MiB, insufficient projected battery, or a projected privacy overrun are excluded. The adaptive ranking combines prior completions, estimated duration, battery and privacy spending. Higher-capacity PCs may complete two epochs. These profile coefficients are assumptions for simulation.")
head("Advanced feature 2  /  Live monitoring")
para("Each round reports selected and completed counts, validation F1, time, bytes, fairness and peak epsilon. The dashboard flags a missed quorum or a completion fraction below 70%. Per-device traces distinguish offline, resource-limited, privacy-limited, disconnected and partial uploads. A user can inspect the same history after training.")
end("Evidence: results/runs/*/clients.json and rounds.jsonl; machine-readable dashboard in results/dashboard.json")

start("04   Privacy and security","Two distinct privacy boundaries","Local DP-SGD limits one record's influence. Secret sharing limits what a single collector observes.")
head("What the private training run accounts for")
para("Opacus clips per-example gradients to norm 1, adds Gaussian noise with multiplier 1.2 and samples Poisson minibatches [3]. Each client maintains a Renyi differential privacy accountant across participations. A forecast excludes a client whose next participation would exceed epsilon 18 at delta 0.00001. A fit that finishes but uploads only one share still consumes budget. These are per-example, per-client training budgets for one experiment. Participation and resource traces are visible.")
head("What crosses the collector boundary")
para("For each coordinate, a client rounds its sample-weighted model parameter at scale 2^20 and appends its sample count. It draws a fresh uniform 64-bit share using OS randomness. The complement is the encoded value minus that share modulo 2^64. Separate subprocesses collect the two streams. Only clients completing both uploads enter the same sealed cohort. Each process returns a sum once; below quorum it discards the shares. Dividing the decoded parameter sums by scale and total sample count yields the weighted mean.")
table(["Protocol probe","Observed behavior"],[
["Two complete + one partial client","Only the two complete clients contributed. Maximum absolute error from a plain weighted mean was %.2g."%R["protocol"]["max_abs_error"]],
["One contributor; minimum two","No model released. Rounds with fewer than the configured minimum keep the previous weights."]],[190,W-2*margin-190])
head("Threat model")
para("The trusted simulation host runs honest clients and orchestration; collectors must follow the protocol and not collude. One collector's individual share is uniformly random. The aggregate and its metadata remain visible. The implementation shares the multi-server trust assumption discussed by Corrigan-Gibbs and Boneh [4]; malicious-client validation, remote authentication and encrypted network transport are outside this simulation. Opacus runs in research mode. Production use requires hardened randomness and a budget policy across releases.")
end("Evidence: results/reliability.json and results/runs/privacy-on/; implementation: src/mls/privacy/")

start("05   Compression and deployment","Picking a model at inference time","A resource decision selects a file that the runtime actually loads.")
head("From weights to runnable artifacts")
para("The selected 30-round seed-42 FedAvg model is saved as a training state dictionary and exported as two TorchScript CPU graphs. Dynamic quantization replaces linear weights with signed 8-bit weights and determines activation scales at runtime. The synthetic generator supplies representative bilingual inputs for evaluation. Text normalization, feature hashing and category labels are shared with the journal and versioned in metadata.")
q=base["quantization"]
table(["Quantity","FP32","INT8"],[
["Deployable graph (bytes)",f"{(E/'models/FP32.pt').stat().st_size:,}",f"{(E/'models/INT8.pt').stat().st_size:,}"],
["Serialized state in benchmark (bytes)",f"{q['FP32']['bytes']:,}",f"{q['INT8']['bytes']:,}"],
["Known-merchant test accuracy",f"{q['FP32']['accuracy']:.1%}",f"{q['INT8']['accuracy']:.1%}"],
["Eager CPU forward, median ms",f"{q['FP32']['single_cpu_ms']:.4f}",f"{q['INT8']['single_cpu_ms']:.4f}"]],[250,125,W-2*margin-375])
head("Device decision and verification")
para("The runtime loads INT8 below 64 MiB available memory or below 20% battery. It loads FP32 otherwise. At the end of the selected run, 9 profiles used INT8 and 15 used FP32. Each profile executed the selected graph on a receipt. The CLI supports a fresh process and a user-supplied receipt, so the reader can change memory or battery and see which graph runs.")
para("The benchmark warms each eager model with 20 calls and reports the median of 101 single-item forwards on one CPU thread. The footprint advantage is clear. For this small input the eager INT8 call was slower on the measured host. Graph packaging adds overhead, so the deployable graph and serialized state have separate size rows. Device time and energy savings would require measurements on actual devices.")
end("Evidence: models/metadata.json, results/runs/random-42/deployment.json and summary.json")

start("06   Model evaluation","Where federation helps",
      f"{headline_config['clients']} simulated devices, {headline_config['rounds']} FedAvg rounds. {privacy_caption}")
table(["Seed 42, 30 rounds","Independent devices","Global model"],[
["Known merchants: accuracy",f"{base['local_only']['accuracy']:.1%}",f"{base['test']['accuracy']:.1%}"],
["Unseen merchants: accuracy",f"{base['unseen_local']['accuracy']:.1%}",f"{base['unseen']['accuracy']:.1%}"],
["Unseen merchants: macro-F1",f"{base['unseen_local']['macro_f1']:.3f}",f"{base['unseen']['macro_f1']:.3f}"]],[230,145,W-2*margin-375])
para("Each independent model starts from the global initialization and replays that client's completed local workload without sharing. Both methods use identical global holdouts. Independent scores are averaged across all 24 devices, including the three that never completed a fit. The 21 active devices completed 265 fits. This measures a deployment with uneven participation; it does not isolate an advantage over the best individual device.")
head("Validation macro-F1 through 30 rounds")
milestones = [row for row in trace("random-42") if row["round"] in (1, 7, 15, 30)]
table(["Validation metric", *[f"Round {r['round']}" for r in milestones]],
      [["Macro-F1", *[f"{r['macro_f1']:.3f}" for r in milestones]],
       ["Accuracy", *[f"{r['accuracy']:.1%}" for r in milestones]]],
      [139] + [(W-2*margin-139)/4] * 4)
para("The global model first crossed validation macro-F1 0.70 in round 7. On familiar merchants, a keyword rule also reached perfect accuracy because it knows the generator vocabulary. Unseen-merchant performance is the more demanding measure. Even this holdout shares purchase vocabulary with training, so production accuracy remains unknown.")
head("Eight-round privacy and algorithm controls")
para("With matched seed, fleet, schedule and secure aggregation, enabling DP changed ordinary test accuracy from %.1f%% to %.1f%% and unseen macro-F1 from %.3f to %.3f. The private run reached peak epsilon %.2f at delta 1e-5. FedProx without DP achieved %.1f%% ordinary accuracy in the same eight-round setting. Private noise is freshly sampled; one private run illustrates a trade-off without establishing a confidence interval."%(100*D["privacy-off"]["test"]["accuracy"],100*D["privacy-on"]["test"]["accuracy"],D["privacy-off"]["unseen"]["macro_f1"],D["privacy-on"]["unseen"]["macro_f1"],D["privacy-on"]["last"]["max_epsilon"],100*D["fedprox"]["test"]["accuracy"]))
end("Evidence: results/runs/random-42/, privacy-on/, privacy-off/ and fedprox/")

start("07   Systems evaluation","Scale, scheduling and failure","Round durations are simulated. Bytes count client tensor payloads and exclude transport framing and collector replies.")
table(["Fleet / selected per round","Completed / selected fits","Mean round (s)","Payload (MB)"],
[[f"{n} / {k}",f"{D[v]['completed_fits']} / {D[v]['selected_fits']}",f"{D[v]['mean_sim_seconds']:.2f}",f"{D[v]['total_payload_bytes']/1e6:.2f}"] for n,k,v in [(12,5,"fleet-12"),(24,10,"privacy-off"),(48,20,"fleet-48")]], [157,128,111,W-2*margin-396])
para("Eight rounds at a fixed total training corpus keep roughly 42%% of devices invited each round. More clients mean smaller local partitions, so shorter simulated rounds can coincide with higher total bytes. At 24 devices, private-sum uploads increased eight-round payload from %.2f MB to %.2f MB relative to ordinary Flower aggregation under the same scheduler."%(D["privacy-plain"]["total_payload_bytes"]/1e6,D["privacy-off"]["total_payload_bytes"]/1e6))
head("Adaptive scheduling across three seeds")
def avg(mode,field,key=None):
    vals=[D[f"{mode}-{seed}"][field] for seed in [41,42,43]]
    return mean([v[key] for v in vals] if key else vals)
table(["Mean over 30-round runs","Random","Adaptive"],[
["Mean simulated round (s)",f"{avg('random','mean_sim_seconds'):.2f}",f"{avg('adaptive','mean_sim_seconds'):.2f}"],
["Mean of per-run P95 (s)",f"{avg('random','p95_sim_seconds'):.2f}",f"{avg('adaptive','p95_sim_seconds'):.2f}"],
["Jain participation fairness",f"{avg('random','last','fairness'):.3f}",f"{avg('adaptive','last','fairness'):.3f}"],
["Unseen-merchant macro-F1",f"{avg('random','unseen','macro_f1'):.3f}",f"{avg('adaptive','unseen','macro_f1'):.3f}"]],[252,120,W-2*margin-372])
para("Across seeds 41-43, adaptive scheduling raised average participation fairness, while tail time increased. At seed 42 it also allocated 385 local epochs versus 265 with random scheduling. Score changes reflect the combined selection and workload policy.")
head("Dropout and restart")
para("With 40% nominal outage, 40% second-share loss and minimum six, all eight rounds raised a quorum alert. The model remained at initialization. Replayed identical shares were counted once and stale uploads were rejected. A separate three-round secure run resumed after round one and exactly matched uninterrupted non-private weights. A resumed private run preserved its accountant. If an interruption leaves a private round's expenditure unknown, restart refuses that run.")
end("Evidence: results/dashboard.json, results/runs/dropout/rounds.jsonl and results/reliability.json")

start("08   Discussion and references","What a deployment still needs","The prototype validates a workflow on one host. A field trial has three separate engineering questions.")
head("First, measure the workload in context")
para("A consented trial could compare time per confirmed receipt and correction rate by language and device. Human corrections in the journal already retain model provenance for this purpose. Introduce a new merchant vocabulary and longer natural descriptions before model selection. Keep calibration, validation and final evaluation separate. Review any real-data privacy budget before collecting results.")
head("Then test the trust and device assumptions")
para("Deploy the collectors under separate administrative control, authenticate peers, encrypt transport and handle key lifecycle and deletion. Decide which parties may observe participation and how large a release cohort must be. Benchmark the two exported graphs on a phone and a tablet with matched batch size, warmup and thread count. Replace the assumed resource model with measured memory, energy and link traces.")
head("Lessons from the implementation")
para("A dashboard precision label became testable only after the runtime loaded the assigned graph in a fresh process. The INT8 backend needed explicit initialization there. Separately, checkpointing weights alone could repeat already-spent private training. The recovery path now stores accountant history at the round boundary and stops on uncertain expenditure. Share loss and complete-fit counters serve different accounting purposes.")
head("References")
for ref in [
"[1] McMahan, B., Moore, E., Ramage, D., Hampson, S., and Aguera y Arcas, B. (2017). Communication-Efficient Learning of Deep Networks from Decentralized Data. AISTATS, PMLR 54, 1273-1282.",
"[2] Li, T., Sahu, A. K., Zaheer, M., Sanjabi, M., Talwalkar, A., and Smith, V. (2020). Federated Optimization in Heterogeneous Networks. Proceedings of Machine Learning and Systems, 2.",
"[3] Abadi, M., Chu, A., Goodfellow, I., McMahan, H. B., Mironov, I., Talwar, K., and Zhang, L. (2016). Deep Learning with Differential Privacy. ACM CCS, 308-318. doi:10.1145/2976749.2978318.",
"[4] Corrigan-Gibbs, H., and Boneh, D. (2017). Prio: Private, Robust, and Scalable Computation of Aggregate Statistics. USENIX NSDI, 259-282."]:
    para(ref,9.5,13)
end("Environment details, pinned packages and reproduction commands accompany the code in the archive.")
c.save()

# Audience edition. PDF is the local slide format specified for this project.
green = colors.HexColor("#14665A")
ink = colors.HexColor("#102E35")
muted = colors.HexColor("#45636A")
pale = colors.HexColor("#E4F1EC")


def label(x, y, t, sz=10, col=muted, font="Helvetica"):
    text_at(x, y, t, sz, col, font)


SW,SH=864,486
c=Canvas(str(ROOT/"FinalPresentation.pdf"),pagesize=(SW,SH))
c.setTitle("Where's My Money? | Pocket Journal")
def slide(num,topic,title):
    c.setFillColor(colors.HexColor("#F8FAF6"));c.rect(0,0,SW,SH,fill=1,stroke=0)
    label(44,446,"POCKET JOURNAL    /    "+topic.upper(),11,green,"Helvetica-Bold")
    label(44,389,title,31,ink,"Helvetica-Bold")
    c.setStrokeColor(colors.HexColor("#D1DFD8"));c.line(44,41,820,41)
    label(44,23,"FEDERATED EDGE INTELLIGENCE   /   SIMULATION STUDY",9)
    label(784,23,f"0{num} / 06",9)

def artwork(name,x,y,w,h):
    with Image.open(ROOT/"app/assets"/name) as im:
        rgba=im.convert("RGBA")
        bg=Image.new("RGBA",rgba.size,"#F8FAF6"); bg.alpha_composite(rgba)
        c.drawImage(ImageReader(bg.convert("RGB")),x,y,w,h,preserveAspectRatio=True,anchor="c",mask="auto")

def copy(t,x,y,w,size=18,col=ink):
    q=Paragraph(t,ParagraphStyle("slide",fontName="Helvetica",fontSize=size,leading=size*1.32,textColor=col))
    _,h=q.wrap(w,SH);q.drawOn(c,x,y-h)
    return y-h

slide(1,"Personal finance","Where's My Money?")
copy("A journal that learns to categorize receipts across devices while the receipts stay local.",44,340,405,23)
label(44,139,"A Chinese-English spending journal",14,green,"Helvetica-Bold")
copy("Train on synthetic transactions. Try a classification in the journal. Keep the final say on every entry.",44,111,452,13,muted)
artwork("spending.webp",470,108,345,240);c.showPage()

slide(2,"The problem","A new shop can be hard to recognize")
label(44,290,"JadeBowl lunch",35,green,"Helvetica-Bold")
label(45,255,"Example receipt description",12)
copy("One phone sees only part of a person's spending world. Another device may know a useful pattern.",45,205,685,21)
copy("The journal suggests a category. The owner can confirm or correct it before saving.",45,112,740,15,muted);c.showPage()

slide(3,"How it works","Devices learn together")
for i,(t,b) in enumerate([("Devices","Train on local examples"),("Two collectors","Add separate shares"),("Coordinator","Build a shared model")]):
    x=44+266*i
    c.setFillColor(pale);c.roundRect(x,235,233,74,8,stroke=0,fill=1)
    label(x+13,278,t,20,green,"Helvetica-Bold");label(x+13,252,b,13)
    if i<2:
        c.setStrokeColor(green);c.line(x+235,271,x+262,271);c.line(x+255,276,x+262,271);c.line(x+255,266,x+262,271)
c.setStrokeColor(green);c.line(684,232,684,196);c.line(684,196,163,196);c.line(163,196,163,229)
label(276,176,"A new model returns to the devices",14,green)
copy("Two separate collectors can add contributions without either one reading a device's update. The simulator assumes the collectors do not collude.",44,130,757,16)
c.showPage()

slide(4,"What improved","Receipts from new shops were easier to classify")
vals=[("Independent devices",base["unseen_local"]["accuracy"],muted),("Shared model",base["unseen"]["accuracy"],green)]
for i,(t,v,color) in enumerate(vals):
    yy=280-i*79
    label(44,yy+10,t,16,ink);c.setFillColor(pale);c.rect(236,yy,435,27,fill=1,stroke=0)
    c.setFillColor(color);c.rect(236,yy,435*v,27,fill=1,stroke=0);label(687,yy+4,f"{v:.1%}",21,color,"Helvetica-Bold")
copy("Accuracy on 1,560 synthetic receipts from held-out merchants. Both approaches used the same local training workload.",44,143,744,16)
copy(f"{headline_config['clients']} devices, {headline_config['rounds']} rounds. {privacy_caption}",44,85,754,14,muted)
c.showPage()

slide(5,"Device choice","A smaller file for constrained devices")
ff=(E/"models/FP32.pt").stat().st_size/1000;ii=(E/"models/INT8.pt").stat().st_size/1000
label(48,280,f"{ff:.1f} KB",43,ink,"Helvetica-Bold");label(51,247,"Full-precision graph",16)
label(449,280,f"{ii:.1f} KB",43,green,"Helvetica-Bold");label(452,247,"Compressed graph",16)
c.setStrokeColor(green);c.line(326,293,413,293);c.line(403,300,413,293);c.line(403,286,413,293)
copy("Both recognized the same share of familiar test purchases. Memory and battery decide which file the simulated device loads.",48,192,719,20)
copy("Smaller files save space. A host CPU benchmark found slower INT8 single-item inference.",48,106,733,14,muted)
c.showPage()

slide(6,"Deployment plan","What would make this useful on a real phone?")
for i,(what,how) in enumerate([("Try it with people","Measure corrections and time per receipt, with consent."),
                               ("Check the device cost","Measure battery, memory and response time on actual phones and tablets."),
                               ("Separate the collectors","Use different operators and authenticated, encrypted connections.")]):
    yy=304-i*77
    label(44,yy,what,19,green,"Helvetica-Bold");copy(how,338,yy+16,460,16)
copy("The prototype already connects a training run to a reviewable journal entry.",44,95,755,15,muted)
c.showPage();c.save()
