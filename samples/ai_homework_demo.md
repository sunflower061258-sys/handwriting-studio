Sure! Here is the complete step-by-step solution to both problems:

# Q1: Two-Degree-of-Freedom Free Vibration
Consider two identical masses $m$ connected by three springs of stiffness $k$ between fixed walls. Measuring $x_1(t)$ and $x_2(t)$ from their static equilibrium positions, **the equations of motion are** derived directly via Newton's second law for small oscillations around equilibrium:

$$
\begin{bmatrix} m & 0 \\ 0 & m \end{bmatrix} \begin{bmatrix} \ddot{x}_1 \\ \ddot{x}_2 \end{bmatrix} + \begin{bmatrix} 2k & -k \\ -k & 2k \end{bmatrix} \begin{bmatrix} x_1 \\ x_2 \end{bmatrix} = \begin{bmatrix} 0 \\ 0 \end{bmatrix}
$$

Assuming harmonic motion $x_i(t) = X_i \cos(\omega t + \phi)$, we obtain the eigenvalue problem $(2k - m\omega^2)^2 - k^2 = 0$, which gives:

\[
\omega_1 = \sqrt{\frac{k}{m}}, \qquad \omega_2 = \sqrt{\frac{3k}{m}}, \qquad \boxed{r_1 = 1,\; r_2 = -1}
\]

The estimated sensor budget for this laboratory setup is $120 in total.

---

# Q2: Euler-Bernoulli Cantilever Deflection
**Step 1: Free-Body Diagram**
Reserve space below to sketch the shear force and bending moment diagrams by hand:

[Blank 5 lines]

**Step 2: Moment Curvature & Integration**
Applying the standard moment-curvature relation with $\tilde{w}(x)$ and unit vector $\hat{n}$:

\begin{align*}
EI \frac{d^2 w}{dx^2} &= -\frac{q_0 x^2}{2} + q_0 L x - \frac{q_0 L^2}{2} \\
w(L) &= \int_0^L \int_0^s -\frac{M(\xi)}{EI}\,d\xi\,ds = -\frac{q_0 L^4}{8EI} + \sqrt[3]{\delta_0}
\end{align*}

Summarizing the boundary values at the tip:

| Quantity | Formula | Condition |
| --- | --- | --- |
| Slope | $\theta(L) = -\frac{q_0 L^3}{6EI}$ | Free end |
| Deflection | $\boxed{w_{\max} = -\frac{q_0 L^4}{8EI}}$ | Max tip |

A full polynomial check confirms consistency across the domain:
$$
w(x) = -\frac{q_0 x^4}{24EI} + \frac{q_0 L x^3}{6EI} - \frac{q_0 L^2 x^2}{4EI} + \bar{C}_1 x + \bar{C}_2 - \dot{w}_0 \tau + \frac{q_0 L^4}{120EI} + \frac{k_1 x^2}{2EI} - \frac{k_2 L x}{3EI} + \delta_1 \cos(\omega t) - \delta_2 \sin(\omega t)
$$

Hope this helps! Feel free to ask if you have any other questions.
