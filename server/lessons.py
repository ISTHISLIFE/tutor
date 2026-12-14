"""Hand-authored, transparent offline lessons. No model output is simulated."""
from copy import deepcopy


def question(prompt, options, correct, explanation, concept, difficulty="Foundational", hint="", dimension="Conceptual understanding"):
    return dict(prompt=prompt, options=options, correct=correct, explanation=explanation,
                concept=concept, difficulty=difficulty, hint=hint, dimension=dimension)


LESSONS = {
    "neural-networks": {
        "topic": "Neural networks", "category": "Computer science", "icon": "network", "color": "sage",
        "description": "From a single neuron to a network that learns. Understand the ideas behind modern machine learning.",
        "scope": "An intuitive introduction to feedforward neural networks and supervised learning.",
        "objectives": ["Explain the role of weights, biases, and activations", "Trace a forward pass", "Describe loss and gradient descent", "Recognise overfitting"],
        "prerequisites": ["Basic algebra", "Functions and graphs"],
        "sections": [
            {"id": "overview", "title": "The big picture", "content": "A neural network is a function with adjustable parameters. It takes an **input**, transforms it through layers, and produces an **output**. During training, examples help the network adjust its parameters so its predictions become more useful.\n\nThink of a network as a team of small pattern detectors. Early layers learn simple combinations; deeper layers can combine those into more complex representations."},
            {"id": "neuron", "title": "Inside a single neuron", "content": "A neuron combines its inputs using **weights**, adds a **bias**, then applies an **activation function**:\n\n$$z = \\sum_{i=1}^{n} w_i x_i + b, \\qquad a = f(z)$$\n\n- **Weights** control how much each input contributes.\n- **Bias** shifts the input to the activation function.\n- **Activation** introduces nonlinearity. ReLU, for example, is $f(z)=\\max(0,z)$.\n\nWithout nonlinear activations, stacking linear layers still gives you a linear function."},
            {"id": "learning", "title": "How a network learns", "content": "1. **Forward pass:** calculate a prediction using the current parameters.\n2. **Loss:** measure how far the prediction is from the target.\n3. **Backpropagation:** use the chain rule to calculate gradients of the loss.\n4. **Update:** move parameters a small step in the direction that reduces loss.\n\nFor a weight $w$ and learning rate $\\eta$:\n\n$$w_{new} = w_{old} - \\eta \\frac{\\partial L}{\\partial w}$$\n\nRepeat this process over training examples. Backpropagation computes the gradients; the optimiser uses them to update the parameters."},
            {"id": "example", "title": "A tiny worked example", "content": "Suppose one neuron has input $x=2$, weight $w=0.5$, and bias $b=-0.2$.\n\n1. Weighted input: $wx = 0.5 \\times 2 = 1$.\n2. Add the bias: $z = 1 - 0.2 = 0.8$.\n3. Apply ReLU: $a = \\max(0, 0.8) = 0.8$.\n\n```python\ndef neuron(x, weight, bias):\n    z = x * weight + bias\n    return max(0, z)  # ReLU\n\nprint(neuron(2, 0.5, -0.2))  # 0.8\n```"},
            {"id": "mistakes", "title": "Common things to watch for", "content": "**Low training loss does not guarantee good generalisation.** Evaluate on held-out data to detect overfitting.\n\n**A bigger network is not automatically better.** More capacity can fit noise. Use validation, regularisation, and appropriate data.\n\n**Learning rate matters.** Very large steps can overshoot; very small steps can make progress slow.\n\n**A neuron is a mathematical abstraction**, not a faithful model of a biological brain cell."},
            {"id": "summary", "title": "Your takeaways", "content": "- Networks are compositions of parameterised functions.\n- Nonlinear activations enable nonlinear relationships.\n- Loss measures prediction error.\n- Backpropagation computes gradients; an optimiser updates parameters.\n- Held-out evaluation tells us about generalisation.\n\n**Go deeper:** [Neural Networks and Deep Learning — Michael Nielsen](http://neuralnetworksanddeeplearning.com/)"}
        ],
        "practice": [
            question("What is the main purpose of an activation function in a neural network?", ["To store the training examples", "To introduce nonlinearity", "To choose the learning rate", "To count the input features"], 1, "Nonlinear activation functions allow a network to model nonlinear relationships. A stack of linear transformations alone is still linear.", "Activation functions", hint="Consider what happens if every layer only multiplies and adds."),
            question("A ReLU neuron receives a weighted sum of −3. What does it output?", ["−3", "3", "0", "1"], 2, "ReLU is max(0, z), so every negative input becomes zero.", "Activation functions", hint="ReLU keeps the larger of zero and the input."),
            question("Which quantity measures how far a prediction is from its target?", ["The bias", "The batch size", "The loss", "The number of layers"], 2, "The loss function quantifies prediction error and gives training an objective to minimise.", "Loss functions"),
            question("For x = 4, w = 0.5, and b = −1, what is ReLU(wx + b)?", ["0", "1", "2", "3"], 1, "First calculate 0.5 × 4 − 1 = 1. ReLU(1) is 1.", "Forward pass", "Intermediate", "Calculate the weighted sum before applying ReLU."),
            question("Training loss keeps falling while validation loss rises. What is the likely problem?", ["Underfitting", "Overfitting", "A missing input layer", "Perfect generalisation"], 1, "The network is fitting the training examples increasingly well while doing worse on held-out examples: a common sign of overfitting.", "Generalisation", "Intermediate", "Compare performance on seen and unseen examples."),
            question("A weight is 0.8, its loss gradient is 0.4, and the learning rate is 0.1. What is the updated weight?", ["0.84", "0.76", "0.4", "0.9"], 1, "Gradient descent subtracts learning rate × gradient: 0.8 − 0.1 × 0.4 = 0.76.", "Gradient descent", "Advanced", "Use w_new = w_old − learning_rate × gradient."),
        ],
        "exam": [
            question("Which parameter shifts a neuron's weighted sum before the activation is applied?", ["Epoch", "Bias", "Loss", "Batch size"], 1, "The bias is added to the weighted sum before activation.", "Neuron parameters", dimension="Factual knowledge"),
            question("Why can adding more purely linear layers fail to improve a model of a nonlinear pattern?", ["Linear layers cannot have biases", "Composing linear transformations still produces a linear transformation", "Each layer erases all inputs", "Linear layers have no trainable weights"], 1, "Composition preserves linearity (or affine structure when biases are included). Nonlinear activations expand the types of functions the network can represent.", "Activation functions"),
            question("A weight is 1.2, its loss gradient is −0.5, and the learning rate is 0.2. What is the updated weight?", ["1.1", "1.2", "1.3", "0.7"], 2, "1.2 − 0.2 × (−0.5) = 1.3. A negative gradient causes the weight to increase.", "Gradient descent", "Intermediate", dimension="Practical application"),
            question("A model gets 99% training accuracy and 65% validation accuracy. Which next step best investigates the issue?", ["Report only training accuracy", "Evaluate regularisation and data quality using the validation set", "Train on the test set until it improves", "Remove the validation set"], 1, "The gap suggests poor generalisation. Validation can guide regularisation and data improvements; preserve an untouched test set for final evaluation.", "Generalisation", "Intermediate", dimension="Independent reasoning"),
        ],
    },
    "python-fundamentals": {
        "topic": "Python fundamentals", "category": "Programming", "icon": "code", "color": "peach",
        "description": "Build a solid foundation in Python, one small, useful idea at a time.",
        "scope": "Variables, collections, control flow, and functions in Python 3.",
        "objectives": ["Choose appropriate data structures", "Use loops and conditions", "Write reusable functions", "Recognise mutation and return values"],
        "prerequisites": ["No programming experience needed"],
        "sections": [
            {"id": "overview", "title": "A language for expressing ideas", "content": "Python is a general-purpose programming language with readable syntax. A program is a sequence of instructions that works with values. Names (often called **variables**) refer to objects.\n\n```python\nname = 'Ada'\nyear = 2026\nprint(f'Hello, {name}!')\n```\n\nIndentation groups statements into blocks. Consistent indentation is part of Python's syntax."},
            {"id": "collections", "title": "Working with collections", "content": "| Type | Useful for | Example |\n|---|---|---|\n| `list` | Ordered, changeable items | `[1, 2, 3]` |\n| `tuple` | Ordered, fixed references | `(10, 20)` |\n| `dict` | Key–value lookups | `{'name': 'Ada'}` |\n| `set` | Unique elements | `{1, 2, 3}` |\n\nLists use **zero-based indexing**: `items[0]` is the first element. A negative index counts from the end: `items[-1]` is the last.\n\nA tuple is immutable, though mutable objects inside it can still change."},
            {"id": "control", "title": "Decisions and repetition", "content": "Use `if` for decisions and `for` to iterate through items:\n\n```python\nscores = [62, 91, 48]\nfor score in scores:\n    if score >= 60:\n        print('Passed')\n    else:\n        print('Keep practising')\n```\n\n`range(3)` produces 0, 1, and 2: the stop value is excluded. Use `==` to compare values and `=` to assign a name."},
            {"id": "functions", "title": "Give an idea a name", "content": "Functions group reusable behaviour. Parameters receive inputs; `return` sends a result back to the caller.\n\n```python\ndef average(values):\n    if not values:\n        return None\n    return sum(values) / len(values)\n\nresult = average([4, 8, 12])  # 8.0\n```\n\n`print` displays text; it does not replace `return`. A function without an explicit return value returns `None`."},
            {"id": "mistakes", "title": "Small details, big differences", "content": "**Aliasing:** `b = a` makes both names refer to the same list. Use `a.copy()` for a shallow copy.\n\n**Mutation:** `list.append()` changes the list and returns `None`. Do not write `items = items.append(4)`.\n\n**Mutable defaults:** avoid `def f(items=[])`; use `None` as the default and create a new list inside.\n\n**Off-by-one errors:** the stop value in `range` and slicing is excluded."},
            {"id": "summary", "title": "Your takeaways", "content": "- Names refer to objects; types belong to objects.\n- Choose collections based on order, mutability, and lookup needs.\n- Indentation defines blocks.\n- Functions return values; printing is a separate action.\n\n**Go deeper:** [The Python Tutorial](https://docs.python.org/3/tutorial/)"},
        ],
        "practice": [
            question("Which Python collection stores key–value pairs?", ["list", "tuple", "dict", "set"], 2, "A dictionary maps keys to values, for example {'name': 'Ada'}.", "Collections", hint="Think of looking up a word and its definition."),
            question("What is the first element of numbers = [10, 20, 30]?", ["numbers[0]", "numbers[1]", "numbers[3]", "numbers.first()"], 0, "Python sequences are zero-indexed, so index 0 refers to the first item.", "Indexing"),
            question("What does a function return if it reaches the end without a return statement?", ["0", "False", "An empty string", "None"], 3, "Python functions implicitly return None when no explicit return value is supplied.", "Functions"),
            question("How many values does range(2, 6) produce?", ["3", "4", "5", "6"], 1, "The values are 2, 3, 4, and 5. The stop value 6 is excluded.", "Control flow", "Intermediate"),
            question("After a = [1, 2]; b = a; b.append(3), what is a?", ["[1, 2]", "[1, 2, 3]", "None", "[3]"], 1, "Both names refer to the same mutable list; appending through b changes the list also referenced by a.", "Mutation", "Intermediate"),
            question("Why is items=None often safer than items=[] as a function default?", ["None is always faster", "A default list is shared across calls", "Python forbids list parameters", "Lists cannot hold strings"], 1, "Default argument objects are created when the function is defined, not on every call. A mutable default can preserve changes between calls.", "Function defaults", "Advanced"),
        ],
        "exam": [
            question("Which keyword sends a value back to the caller of a function?", ["print", "return", "send", "yieldfrom"], 1, "return supplies the function's result to its caller.", "Functions", dimension="Factual knowledge"),
            question("Why does b = a.copy() behave differently from b = a for a list of numbers?", ["It sorts the numbers", "It creates a separate outer list", "It converts to a tuple", "It makes a immutable"], 1, "A shallow copy creates a new outer list. Assigning b = a creates another reference to the same list.", "Mutation"),
            question("What is sum([n for n in range(4) if n % 2 == 0])?", ["0", "2", "4", "6"], 1, "range(4) yields 0, 1, 2, 3. The even values are 0 and 2, and their sum is 2.", "Control flow", "Intermediate", dimension="Practical application"),
            question("A function prints a total, but assigning its call to result gives None. What is the best fix?", ["Call it twice", "Use return total in the function", "Make result global", "Convert None to a string"], 1, "Printing sends text to output; returning provides a value to the caller. The calculation needs an explicit return.", "Functions", "Intermediate", dimension="Independent reasoning"),
        ],
    },
    "linear-algebra": {
        "topic": "Linear algebra", "category": "Mathematics", "icon": "shapes", "color": "lavender",
        "description": "Find the patterns in vectors, matrices, and the transformations between them.",
        "scope": "An introduction to vectors, dot products, matrices, and linear transformations in two dimensions.",
        "objectives": ["Add and scale vectors", "Calculate a dot product", "Apply a matrix to a vector", "Interpret linear dependence"],
        "prerequisites": ["Basic algebra", "Cartesian coordinates"],
        "sections": [
            {"id": "overview", "title": "A language for space and structure", "content": "Linear algebra studies **vectors**, **vector spaces**, and **linear transformations**. It gives us tools for geometry, data analysis, physics, and machine learning.\n\nA vector can represent a direction and magnitude, a point relative to an origin, or a list of features. In two dimensions we write $\\mathbf{v}=(v_1,v_2)$."},
            {"id": "vectors", "title": "Vectors: add and scale", "content": "Add vectors component by component:\n\n$$(2,1)+(3,-1)=(5,0)$$\n\nMultiplying by a scalar stretches, shrinks, or reverses a vector:\n\n$$3(2,1)=(6,3)$$\n\nThe magnitude of $(x,y)$ is $\\sqrt{x^2+y^2}$. A unit vector has magnitude 1."},
            {"id": "dot", "title": "The dot product", "content": "Multiply corresponding components, then add:\n\n$$(a,b)\\cdot(c,d)=ac+bd$$\n\nGeometrically, $\\mathbf{u}\\cdot\\mathbf{v}=\\|\\mathbf{u}\\|\\|\\mathbf{v}\\|\\cos\\theta$.\n\nFor two nonzero vectors, a zero dot product means they are perpendicular. The dot product returns a **scalar**, not another vector."},
            {"id": "matrices", "title": "Matrices move vectors", "content": "A matrix can describe a linear transformation. Multiply each row by the input vector using a dot product:\n\n$$\\begin{pmatrix}2&0\\\\0&3\\end{pmatrix}\\begin{pmatrix}1\\\\2\\end{pmatrix}=\\begin{pmatrix}2\\\\6\\end{pmatrix}$$\n\nThis matrix stretches the horizontal coordinate by 2 and the vertical coordinate by 3.\n\nThe columns tell you where the standard basis vectors go. Matrix multiplication order matters: in general $AB\\ne BA$."},
            {"id": "independence", "title": "Independence and common mistakes", "content": "Vectors are **linearly dependent** if one can be built from a combination of the others in a nontrivial way. For example, $(2,4)$ is twice $(1,2)$, so the pair is dependent.\n\n**A zero determinant** of a square matrix means it is singular: it has no inverse. In 2D, its transformation collapses the plane into a line or a point.\n\n**Check dimensions first.** An $m\\times n$ matrix multiplies a vector with $n$ components to produce $m$ components."},
            {"id": "summary", "title": "Your takeaways", "content": "- Add and scale vectors component by component.\n- A dot product measures alignment and returns a scalar.\n- Matrices represent linear transformations.\n- The matrix columns are transformed basis vectors.\n- Independent vectors add new directions.\n\n**Go deeper:** [Essence of Linear Algebra — 3Blue1Brown](https://www.3blue1brown.com/topics/linear-algebra)"},
        ],
        "practice": [
            question("What is (2, 3) + (4, −1)?", ["(6, 2)", "(8, −3)", "(2, 4)", "(6, 4)"], 0, "Add corresponding components: (2+4, 3−1) = (6, 2).", "Vector addition", hint="Work with the first components, then the second components."),
            question("What type of value does the dot product of two vectors return?", ["A matrix", "A vector", "A scalar", "A set"], 2, "The dot product adds component-wise products into a single number, a scalar.", "Dot product"),
            question("What is the magnitude of (3, 4)?", ["7", "5", "12", "25"], 1, "The magnitude is √(3²+4²) = √25 = 5.", "Vector magnitude"),
            question("What is (1, 2) · (3, 4)?", ["(3, 8)", "7", "11", "10"], 2, "Multiply corresponding components and add: 1×3 + 2×4 = 11.", "Dot product", "Intermediate"),
            question("The matrix diag(2, 3) acts on (2, 1). What is the result?", ["(2, 3)", "(4, 3)", "(4, 2)", "(5, 4)"], 1, "The diagonal matrix scales x by 2 and y by 3, producing (4, 3).", "Matrix transformations", "Intermediate"),
            question("A 2×2 matrix has determinant zero. What can you conclude?", ["It is the identity", "It always rotates by 90°", "It has no inverse", "All entries are zero"], 2, "A zero determinant means the matrix is singular. The plane is collapsed into a lower-dimensional space.", "Linear independence", "Advanced"),
        ],
        "exam": [
            question("A vector of magnitude 1 is called what?", ["A zero vector", "A unit vector", "A dependent vector", "An inverse vector"], 1, "Unit vectors have magnitude 1.", "Vector magnitude", dimension="Factual knowledge"),
            question("Two nonzero vectors have a dot product of zero. What does this mean geometrically?", ["They are parallel", "They are perpendicular", "They have equal length", "They are identical"], 1, "The cosine of the angle is zero, so the angle is 90 degrees.", "Dot product"),
            question("What does the matrix with rows [1, 2] and [0, 1] produce when multiplied by (3, 2)?", ["(3, 2)", "(7, 2)", "(5, 3)", "(6, 2)"], 1, "Take row-wise dot products: 1×3+2×2 = 7, and 0×3+1×2 = 2.", "Matrix transformations", "Intermediate", dimension="Practical application"),
            question("Why can (1, 2) and (2, 4) not form a basis for the whole 2D plane?", ["Their components are positive", "They point along the same line", "Neither has length 1", "There are only two vectors"], 1, "One is a multiple of the other. Their combinations only span a line, so they do not provide two independent directions.", "Linear independence", "Intermediate", dimension="Independent reasoning"),
        ],
    },
}


def get_lesson(key):
    return deepcopy(LESSONS[key])


def find_lesson(topic):
    normal = topic.strip().lower().replace("-", " ")
    aliases = {"python": "python-fundamentals", "machine learning": "neural-networks", "neural network": "neural-networks"}
    if normal in aliases:
        return aliases[normal]
    return next((k for k, v in LESSONS.items() if v["topic"].lower() == normal), None)
