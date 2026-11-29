## Mental Model

GraphQL (GQL) is a query interface that allows clients to fetch/mutate data with a flexible query string describing exactly what they want. For example, for an online shopping site, to review orders of a particular user, a typical REST API will require several calls (`GET /users/42`, `GET /users/42/orders`, `GET /orders/70/items`, etc) to obtain information about the user and ordered items. With GQL, a single query can retrieve the same information:

```graphql
query {
  user(id: 42) {
    name
    orders(first: 5) {
      id
      total
      items { sku quantity }
    }
  }
}
```

This example query gets the user's `name` with `id` 42 and his/her first 5 orders, listing item `sku` and `quantity` on each order.

GraphQL is a layer that sits between the client and the backend data access code; **it does NOT replace the storage system, database schema, ORM, or database queries (e.g. SQL)**, and it can easily co-exist with REST and other protocols. Think of it as a client-facing query feature rather than backend system architecture.

## Adoption

The GQL library already offers a powerful toolbox (in multiple languages) that handles query/schema parsing, validation, execution pipeline, and dev tooling etc.; as service owner, we define the schema, resolvers, auth logic, and other configurations that control server side behavior. Using the same online shopping site example, this schema can be written to enable the query of users and orders:

```graphql
type User {
  id: ID!
  name: String!
  orders(first: Int): [Order!]!
}

type Query {
  user(id: ID!): User
}
```

Schema defines the allowed query shapes; to fetch data, resolvers have to be implemented to access the datastore:

```js
const resolvers = {
  Query: {
    // Called for `user(id: 42)`
    user: (parent, args, context) => {
      return context.db.users.findById(args.id);
    },
  },

  User: {
    // Called for `orders(first: 5)` on each User
    orders: (user, args, context) => {
      return context.db.orders.findByUserId(user.id, { limit: args.first });
    },
  },
};
```

The above implementation resolves user and order information using standard ORM with SQL backend. It is key to note that **GraphQL itself does NOT control the backend data access code**, and it is up to the implementer to optimize data resolution logic and avoid performance bottlenecks with large complex queries. DataLoader pattern is commonly used to coalesce similar requests (e.g. `findById` for multiple users) into a single database query (e.g. via `WHERE user_id IN (...)`).

## Practical Tradeoffs

GraphQL has these main benefits:
1. **Front-end autonomy** - the flexibility of the query language allows the front-end team to develop quickly without backend changes.
2. **Bandwidth saving** - this is two-fold; with precise fetching, only needed data is transferred, and with query graph, fewer round trips are required to get all the data between client and server.
3. **Schema unification** - GQL integration can stitch together several heterogenous datastores with a common interface and unified federation.

However, GQL comes with some sharp costs: performance risks with client-controlled queries, loss of simple URL-base caching, and harder security. Many of those can be addressed with sophisticated implementation, but the added complexity makes the code more brittle and difficult to evolve. As a rule of thumb, most web services are better off starting with REST APIs, and if a pain point emerges (e.g. too many round trips for too little information), then consider adding GQL as a solution.
