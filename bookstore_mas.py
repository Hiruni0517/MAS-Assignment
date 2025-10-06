"""
bookstore_mas.py

Single-file Bookstore Management System (BMS) using an ontology (Owlready2)
and a multi-agent simulation (Mesa).

Requirements implemented:
1. Ontology classes: Book, Customer, Employee, Order, Inventory.
2. Properties: HasAuthor, HasGenre, HasPrice, AvailableQuantity, Purchases, WorksAt.
3. SWRL rules (described and implemented procedurally):
   - If a Customer purchases a Book -> reduce stock by 1 and mark that Customer purchased it.
   - If Inventory.AvailableQuantity < threshold -> trigger Employee to restock.
4. Agents: CustomerAgent, EmployeeAgent, BookAgent (all Mesa agents).
5. Communication: MessageBus for "purchase", "restock", and "notify" messages.
6. Simulation: Mesa Model with a schedule that runs for several steps.
7. At the end, prints a summary of book sales and restocks.

Usage:
  Ensure Python 3.10+ and install dependencies:
    pip install owlready2 mesa

  Then run:
    python "e:/MAS Assignment/bookstore_mas.py"

This file is intentionally self-contained and commented.
"""

from __future__ import annotations
import random
import sys
from collections import defaultdict
from typing import Any, Dict, List

# Try to import Owlready2; if unavailable we create minimal stubs so the
# simulation can still run (ontology-free fallback mode).
USE_OWL = True
try:
    from owlready2 import get_ontology, Thing, DataProperty, ObjectProperty, World
except Exception:
    USE_OWL = False

try:
    from mesa import Agent, Model
    # newer mesa may expose scheduler differently; try import, otherwise provide a fallback
    try:
        from mesa.time import RandomActivation
    except Exception:
        RandomActivation = None
except Exception as e:
    print("Missing dependency 'mesa'. Install with: pip install mesa")
    raise


# --------------------------
# Ontology construction
# --------------------------


# Build ontology or stubs
ONTO_IRI = "http://example.org/bookstore.owl"

if USE_OWL:
    world = World()
    onto = world.get_ontology(ONTO_IRI)

    with onto:
        # Classes
        class Book(Thing):
            pass

        class Customer(Thing):
            pass

        class Employee(Thing):
            pass

        class Order(Thing):
            pass

        class Inventory(Thing):
            pass

        # Data properties
        class HasAuthor(DataProperty):
            domain = [Book]
            range = [str]

        class HasGenre(DataProperty):
            domain = [Book]
            range = [str]

        class HasPrice(DataProperty):
            domain = [Book]
            range = [float]

        class AvailableQuantity(DataProperty):
            domain = [Inventory]
            range = [int]

        # Object properties
        class Purchases(ObjectProperty):
            domain = [Customer]
            range = [Book]

        class WorksAt(ObjectProperty):
            domain = [Employee]
            range = [Inventory]
else:
    # Lightweight stub objects to emulate ontology individuals enough for
    # the simulation. These are plain Python objects with the same named
    # attributes used by the model (Purchases, WorksAt, AvailableQuantity).
    class SimpleObj:
        def __init__(self, name: str):
            self.name = name
            # these defaults mimic Owlready2 list-valued properties
            self.Purchases: List[Any] = []
            self.WorksAt: List[Any] = []
            self.AvailableQuantity: List[int] = []

        def __repr__(self):
            return f"<Stub {self.name}>"

    class StubFactory:
        def __call__(self, name: str):
            return SimpleObj(name)

    class OntoStub:
        Book = StubFactory()
        Customer = StubFactory()
        Employee = StubFactory()
        Order = StubFactory()
        Inventory = StubFactory()

    onto = OntoStub()

# Note: Owlready2 supports SWRL rules but here we implement the rule effects
# procedurally in agents so the simulation runs deterministically and is easy
# to follow. We'll, however, annotate the intended SWRL rules as comments.

"""
SWRL rules (intended):

1) Customer(?c) ^ Book(?b) ^ purchases(?c, ?b) -> Inventory(?i) ^ hasBook(?i, ?b) ^ AvailableQuantity(?i, ?q) ^ swrlb:subtract(?q1, ?q, 1) ^ AvailableQuantity(?i, ?q1)

2) Inventory(?i) ^ AvailableQuantity(?i, ?q) ^ swrlb:lessThan(?q, threshold) -> Employee(?e) ^ WorksAt(?e, ?i) ^ restockAction(?e, ?i)

We implement the concrete effects of these rules in Python in BookAgent (for purchases)
and EmployeeAgent (for restocking).
"""


# --------------------------
# Simple Message Bus
# --------------------------

class Message:
    def __init__(self, sender: str, receiver: str, type: str, payload: Any = None):
        self.sender = sender
        self.receiver = receiver
        self.type = type
        self.payload = payload


class MessageBus:
    """A very small message bus where agents register with a name and
    can send messages to each other.
    """

    def __init__(self):
        self.queues: Dict[str, List[Message]] = defaultdict(list)

    def register(self, name: str):
        # ensure queue exists
        self.queues[name]

    def send(self, msg: Message):
        if msg.receiver not in self.queues:
            # ignore messages to unknown agents
            return
        self.queues[msg.receiver].append(msg)

    def get_messages(self, name: str) -> List[Message]:
        msgs = list(self.queues[name])
        self.queues[name].clear()
        return msgs


# --------------------------
# Mesa Agents
# --------------------------

class BookAgent(Agent):
    """Represents a Book in the system. It listens for 'purchase' and 'restock'
    messages and mutates the ontology accordingly.
    """

    def __init__(self, model, book_individual, inventory_individual):
        # Mesa Agent signature: Agent(model, *args, **kwargs)
        super().__init__(model)
        self.book = book_individual
        self.inventory = inventory_individual
        self.name = f"BookAgent-{self.book.name}"
        model.bus.register(self.name)

    def step(self):
        # Process messages
        for msg in self.model.bus.get_messages(self.name):
            if msg.type == "purchase":
                buyer = msg.payload.get("buyer")
                self._handle_purchase(buyer)
            elif msg.type == "restock":
                amount = msg.payload.get("amount", 0)
                self._handle_restock(amount, msg.sender)

    def _handle_purchase(self, buyer_individual):
        # Procedural implementation of SWRL purchase rule
        qty = int(self.inventory.AvailableQuantity[0]) if self.inventory.AvailableQuantity else 0
        if qty <= 0:
            # out of stock, notify buyer
            self.model.bus.send(Message(self.name, f"CustomerAgent-{buyer_individual.name}", "notify", {"msg": "out_of_stock", "book": self.book}))
            return

        # reduce stock by 1
        new_qty = qty - 1
        self.inventory.AvailableQuantity = [new_qty]

        # mark that customer purchased the book (object property)
        buyer_individual.Purchases.append(self.book)

        # increment model counters
        self.model.book_sales[self.book.name] += 1

        # notify buyer of success
        self.model.bus.send(Message(self.name, f"CustomerAgent-{buyer_individual.name}", "notify", {"msg": "purchase_ok", "book": self.book}))

        # if inventory below threshold, notify employees
        if new_qty < self.model.restock_threshold:
            # broadcast notify to employees
            for emp in self.model.employee_agents:
                self.model.bus.send(Message(self.name, emp.name, "notify", {"reason": "low_stock", "book": self.book, "inventory": self.inventory}))

    def _handle_restock(self, amount: int, sender_name: str):
        qty = int(self.inventory.AvailableQuantity[0]) if self.inventory.AvailableQuantity else 0
        new_qty = qty + amount
        self.inventory.AvailableQuantity = [new_qty]
        # record restock
        self.model.restock_counts[self.book.name] += 1
        # notify customers or log
        # (for simplicity we just print a short trace)
        print(f"{sender_name} restocked {self.book.name} by {amount}. New qty: {new_qty}")


class CustomerAgent(Agent):
    """Customer randomly browses and purchases books if available."""

    def __init__(self, model, customer_individual):
        super().__init__(model)
        self.customer = customer_individual
        self.name = f"CustomerAgent-{self.customer.name}"
        model.bus.register(self.name)

    def step(self):
        # Browse: pick a random book and attempt purchase with some probability
        if random.random() < self.model.buy_probability:
            book_agent = random.choice(self.model.book_agents)
            # send purchase message
            self.model.bus.send(Message(self.name, book_agent.name, "purchase", {"buyer": self.customer}))

        # process notifications (purchase success / failure)
        for msg in self.model.bus.get_messages(self.name):
            if msg.type == "notify":
                payload = msg.payload
                if payload.get("msg") == "purchase_ok":
                    print(f"{self.customer.name} successfully purchased {payload.get('book').name}")
                elif payload.get("msg") == "out_of_stock":
                    # simulated reaction: maybe try later
                    pass


class EmployeeAgent(Agent):
    """Employee monitors inventory and restocks when low."""

    def __init__(self, model, employee_individual):
        super().__init__(model)
        self.employee = employee_individual
        self.name = f"EmployeeAgent-{self.employee.name}"
        model.bus.register(self.name)

    def step(self):
        # Proactive monitoring: scan all inventories this employee works at
        # (we assume WorksAt points to inventory individuals)
        inventories = list(self.employee.WorksAt) if hasattr(self.employee, 'WorksAt') else []
        for inv in inventories:
            qty = int(inv.AvailableQuantity[0]) if inv.AvailableQuantity else 0
            if qty < self.model.restock_threshold:
                # perform restock
                self._restock_inventory(inv)

        # process notifications (like explicit low stock alerts)
        for msg in self.model.bus.get_messages(self.name):
            if msg.type == "notify":
                payload = msg.payload
                if payload.get("reason") == "low_stock":
                    inv = payload.get("inventory")
                    self._restock_inventory(inv, book=payload.get("book"))

    def _restock_inventory(self, inventory_individual, book=None):
        amount = self.model.restock_amount
        qty = int(inventory_individual.AvailableQuantity[0]) if inventory_individual.AvailableQuantity else 0
        new_qty = qty + amount
        inventory_individual.AvailableQuantity = [new_qty]

        # find book name for counters if we can
        book_name = book.name if book is not None else None
        if not book_name:
            # try to infer from inventory (we will attach a Python attribute mapping in the model)
            book_name = self.model.inventory_to_book.get(inventory_individual, None)

        if book_name:
            self.model.restock_counts[book_name] += 1

        # tell the corresponding book agent about the restock
        for b_agent in self.model.book_agents:
            if b_agent.inventory is inventory_individual:
                self.model.bus.send(Message(self.name, b_agent.name, "restock", {"amount": amount}))


# --------------------------
# Mesa Model
# --------------------------

class BookstoreModel(Model):
    def __init__(self, seed: int = 42, restock_threshold: int = 2, restock_amount: int = 5, buy_probability: float = 0.5):
        super().__init__()
        random.seed(seed)
        # Ensure a scheduler is available. If the mesa package doesn't
        # provide RandomActivation (older/newer differences), provide a
        # minimal compatible fallback.
        if RandomActivation is None:
            class SimpleRandomActivation:
                def __init__(self, model):
                    self.model = model
                    self.agents = []

                def add(self, agent):
                    self.agents.append(agent)

                def step(self):
                    agents = list(self.agents)
                    random.shuffle(agents)
                    for a in agents:
                        a.step()

            self.schedule = SimpleRandomActivation(self)
        else:
            self.schedule = RandomActivation(self)
        self.bus = MessageBus()

        # parameters
        self.restock_threshold = restock_threshold
        self.restock_amount = restock_amount
        self.buy_probability = buy_probability

        # bookkeeping
        self.book_sales: Dict[str, int] = defaultdict(int)
        self.restock_counts: Dict[str, int] = defaultdict(int)

        # lists of agents
        self.book_agents: List[BookAgent] = []
        self.customer_agents: List[CustomerAgent] = []
        self.employee_agents: List[EmployeeAgent] = []

        # mapping inventory -> book name (helper)
        self.inventory_to_book: Dict[Any, str] = {}

        # Build ontology individuals (seed data)
        self._create_seed_data()

        # Create agents aligned with ontology individuals
        self._create_agents()

    def _create_seed_data(self):
        # Create some books
        b1 = onto.Book("Book_The_Hobbit")
        b1.HasAuthor = ["J.R.R. Tolkien"]
        b1.HasGenre = ["Fantasy"]
        b1.HasPrice = [12.99]

        b2 = onto.Book("Book_Python101")
        b2.HasAuthor = ["Jane Doe"]
        b2.HasGenre = ["Programming"]
        b2.HasPrice = [39.50]

        b3 = onto.Book("Book_Mystery_Novel")
        b3.HasAuthor = ["A. Sleuth"]
        b3.HasGenre = ["Mystery"]
        b3.HasPrice = [8.75]

        # Create inventories (one per book for simplicity)
        inv1 = onto.Inventory("Inv_The_Hobbit")
        inv1.AvailableQuantity = [10]

        inv2 = onto.Inventory("Inv_Python101")
        inv2.AvailableQuantity = [5]

        inv3 = onto.Inventory("Inv_Mystery_Novel")
        inv3.AvailableQuantity = [1]

        # Attach mapping so employees can infer book names from inventory
        self.seed_books = [b1, b2, b3]
        self.seed_inventories = [inv1, inv2, inv3]

        # Create customers
        c1 = onto.Customer("Alice")
        c2 = onto.Customer("Bob")
        c3 = onto.Customer("Charlie")
        c4 = onto.Customer("Dana")
        self.seed_customers = [c1, c2, c3, c4]

        # Create an employee and assign worksAt relationships
        e1 = onto.Employee("Eve")
        # make Eve work at all inventories
        e1.WorksAt = [inv1, inv2, inv3]
        self.seed_employees = [e1]

        # Link inventories to books via a helper dict (not in ontology, just for convenience)
        for b, inv in zip(self.seed_books, self.seed_inventories):
            self.inventory_to_book[inv] = b.name

    def _create_agents(self):
        uid = 0

        # Create BookAgents
        for b, inv in zip(self.seed_books, self.seed_inventories):
            agent = BookAgent(self, b, inv)
            self.book_agents.append(agent)
            # If scheduler expects add(agent) this works; our SimpleRandomActivation also supports add
            self.schedule.add(agent)

        # Create CustomerAgents
        for c in self.seed_customers:
            agent = CustomerAgent(self, c)
            self.customer_agents.append(agent)
            self.schedule.add(agent)

        # Create EmployeeAgents
        for e in self.seed_employees:
            agent = EmployeeAgent(self, e)
            self.employee_agents.append(agent)
            self.schedule.add(agent)

    def step(self):
        # One step: all agents get a chance to act
        self.schedule.step()


# --------------------------
# Runner / main
# --------------------------

def run_simulation(steps: int = 20):
    print("Starting Bookstore MAS simulation...")
    model = BookstoreModel(seed=42, restock_threshold=2, restock_amount=5, buy_probability=0.6)

    for i in range(steps):
        print(f"\n=== Simulation step {i+1} ===")
        model.step()

    # Summary
    print("\n=== Simulation Summary ===")
    print("Book sales:")
    for book_name, sales in model.book_sales.items():
        print(f"  {book_name}: {sales} sold")

    print("\nRestock events:")
    for book_name, rc in model.restock_counts.items():
        print(f"  {book_name}: {rc} restocks")

    # Print final inventory
    print("\nFinal inventory levels:")
    for inv, book_name in model.inventory_to_book.items():
        qty = int(inv.AvailableQuantity[0]) if inv.AvailableQuantity else 0
        print(f"  {book_name}: {qty} units")

    # Optional: show which customers purchased what
    print("\nCustomer purchases:")
    for c in model.seed_customers:
        purchased = [b.name for b in c.Purchases] if hasattr(c, 'Purchases') else []
        print(f"  {c.name}: {purchased}")


if __name__ == "__main__":
    try:
        run_simulation(steps=20)
    except Exception as e:
        print("Error running simulation:", e)
        raise
