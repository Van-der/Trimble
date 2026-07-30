# Campus Evaluation Challenge: Flash Sale Inventory Engine

## Design, Implementation & Testing (AI-Assisted)

---

### 1. The Challenge

Design and build an **inventory engine** for a flash-sale event. Multiple customers attempt to reserve and purchase products at the same time while stock is limited. The system must process each reservation request instantly and must **never oversell** stock.

You must derive your object model, data design, application interface, and implementation from the requirements below. No starter code or templates are provided.

**Language:** C++, C#, Java, or Python  
**Time:** 60 minutes 

---

### 2. Domain

#### 2.1 Flash Sale

A flash sale is a time-bounded selling event with a fixed catalog of products. Each product has a limited quantity available for purchase. Many customers may attempt to buy the same product at the same time.

#### 2.2 Products & Stock

Each product in the sale must have identifiable metadata and a **finite stock count**. The system must track how much stock is still available for new reservations and how much has already been committed.

#### 2.3 Reservations & Purchases

Customers do not purchase directly in one step. The flow is:

1. **Reserve** — a customer requests to hold a quantity of a product. The system accepts or rejects the request immediately based on current availability.
2. **Confirm purchase** — a customer completes a previously accepted reservation, permanently committing the stock as sold.
3. **Cancel reservation** — a customer releases a reservation before purchase, returning the held stock to availability.

You define how reservations are represented, how stock is accounted for at each stage, and how reservation state changes over time.

---

### 3. User Roles


| Role           | Capabilities                                                                                          |
| -------------- | ----------------------------------------------------------------------------------------------------- |
| **Sale Admin** | Set up the flash sale catalog and initial stock levels for each product.                              |
| **Customer**   | View product availability, create reservations, confirm purchases, and cancel their own reservations. |


Access rules:

- Customers must not confirm or cancel another customer's reservation.
- Customers must not modify catalog or stock setup.
- Violations must produce clear, consistent error responses.

Role and user identity enforcement is your design decision. Document your approach.

---

### 4. Functional Requirements

The system must support:

1. **Set up sale inventory** — a Sale Admin registers products for the flash sale with an initial stock quantity.
2. **View availability** — any user can query a product's current availability status.
3. **Reserve stock** — a Customer requests to reserve a quantity of a product. The response must be immediate: accepted with a reservation reference, or rejected with a reason.
4. **Confirm purchase** — a Customer converts an accepted reservation into a completed purchase.
5. **Cancel reservation** — a Customer cancels an accepted reservation that has not yet been purchased.

---

### 5. Business Rules

- **No overselling** — the system must never accept reservations or purchases that would commit more units than the product's total stock, including under concurrent requests.
- **Instant reservation decision** — a reserve request must succeed or fail at request time; partial acceptance is not allowed unless the customer explicitly requests a lower quantity and that quantity is available.
- **Stock holds on reserve** — accepted reservations must reduce availability for other customers until the reservation is purchased or cancelled.
- **Valid state transitions only** — a reservation that is already purchased or cancelled cannot be purchased or cancelled again.
- **Quantity rules** — reservation quantity must be a positive integer. Zero or negative quantities must be rejected.

Undefined behaviour is not acceptable. State your rules explicitly in code or brief inline documentation.

---

### 6. Technical Requirements

- Apply **object-oriented design** with clear separation of responsibilities.
- **Store** sale, product, reservation, and purchase data for the lifetime of your application. You choose the storage approach and schema.
- Expose the required functionality through a **runnable application interface**.
- Handle **concurrent reservation requests** safely. Multiple customers may attempt to reserve the same product at the same time. Your solution must remain correct under concurrent access. Briefly document your concurrency strategy.
- Write **unit tests** using a standard framework for your language. All submitted tests must pass at the end of the round.

#### Implementation Flexibility

You may simplify how you expose, access, and store data if that helps you deliver a working solution within the time limit:

- **Interface:** A **REST API** or a **CLI** — use whichever you are more comfortable with.
- **Roles:** Pass role and user context however suits your interface — for example, custom headers, CLI arguments, or request parameters. A full login or token system is not required.
- **Storage:** **In-memory**, a **local database** (e.g., SQLite), or any other approach you prefer. Persistence across application restarts is preferred but not mandatory.

Document your choices briefly so the interviewer can exercise your system during review.

---

### 7. Deliverables

You may use AI assistants (ChatGPT, Claude, Copilot, Cursor, etc.).

1. **Class diagram (Mermaid)** — object model, relationships, and major components.
2. **Data schema** — as you designed it (tables, collections, or equivalent).
3. **Interface summary** — sufficient to demonstrate all required workflows.
4. **Working implementation** — stored data, runnable interface, and concurrency-safe reservation logic.
5. **Unit tests** — covering primary flows and failure scenarios you identified, including at least one scenario that validates oversell prevention.
6. **AI usage review (in-person)** — walk the interviewer through your prompts and code on your laptop. No separate submission.

